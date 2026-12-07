"""Очередь рендера для нескольких воркеров: атомарный разбор, аренда с пульсом, возврат брошенных задач."""
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from clipfactory.main import create_app
from clipfactory.store import MAX_ATTEMPTS, Store
from clipfactory.worker import main as worker_main
from clipfactory.worker import parse
from conftest import GOOD, FakeLLM

CORE = Path(__file__).resolve().parents[1]


def mk(tmp_path, n=1):
    st = Store(tmp_path / "db.sqlite3")
    pids = [st.create_project(title=f"p{i}")["id"] for i in range(n)]
    return st, pids


def test_claim_is_atomic_across_processes_connections(tmp_path):
    st, pids = mk(tmp_path, 1)
    for _ in range(40):
        st.enqueue(pids[0])
    other = Store(tmp_path / "db.sqlite3", recover=False)  # второе соединение, как у другого процесса
    got, lock = [], threading.Lock()

    def grab(s, wid):
        while True:
            j = s.claim(wid)
            if not j:
                return
            with lock:
                got.append(j["id"])

    ts = [threading.Thread(target=grab, args=(s, f"w{i}")) for i, s in enumerate([st, other] * 4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(got) == 40 and len(set(got)) == 40
    assert st.claim("x") is None


def test_preview_first_and_kinds(tmp_path):
    st, (pid,) = mk(tmp_path)
    full = st.enqueue(pid, "full")
    time.sleep(0.01)
    prev = st.enqueue(pid, "preview")
    assert st.claim("w", kinds=["full"])["id"] == full["id"]
    st.set_job(full["id"], status="queued")
    j = st.claim("w")
    assert j["id"] == prev["id"] and j["status"] == "rendering" and j["worker"] == "w" and j["attempts"] == 1


def test_lease_heartbeat_and_reap(tmp_path):
    st, (pid,) = mk(tmp_path)
    jid = st.enqueue(pid)["id"]
    st.claim("w", lease_s=60)
    assert st.heartbeat(jid, "w") and not st.heartbeat(jid, "other")
    assert st.reap() == 0  # аренда жива
    for attempt in range(1, MAX_ATTEMPTS):
        assert st.reap(now=time.time() + 120) == 1  # воркер пропал
        j = st.get_job(jid)
        assert j["status"] == "queued" and j["worker"] is None and j["attempts"] == attempt
        assert not st.heartbeat(jid, "w")  # старый воркер узнаёт, что задача не его
        st.claim("w2", lease_s=60)
    st.reap(now=time.time() + 120)
    j = st.get_job(jid)
    assert j["status"] == "error" and f"{MAX_ATTEMPTS} раза" in j["error"]
    # отменённая во время рендера и брошенная — отменена
    jid2 = st.enqueue(pid)["id"]
    st.claim("w", lease_s=60)
    st.cancel_job(jid2)
    st.reap(now=time.time() + 120)
    assert st.get_job(jid2)["status"] == "cancelled"


def test_release_and_startup_recovery(tmp_path):
    st, (pid,) = mk(tmp_path)
    jid = st.enqueue(pid)["id"]
    st.claim("local-x", lease_s=600)
    st.update_project(pid, state="generating")
    worker = Store(tmp_path / "db.sqlite3", recover=False)
    assert worker.get_project(pid)["state"] == "generating"  # воркер не трогает генерации процесса API
    assert worker.get_job(jid)["status"] == "rendering"      # и чужие живые рендеры
    assert st.release("local-x") == 1 and st.get_job(jid)["status"] == "queued"
    Store(tmp_path / "db.sqlite3")  # процесс API после перезапуска
    assert st.get_project(pid)["state"] == "error"


def test_lost_lease_writes_nothing(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25,
                     lease_s=0.15)
    c = TestClient(app)
    pid = c.post("/api/projects", json={"script": GOOD}).json()["id"]
    jid = c.post(f"/api/projects/{pid}/render").json()["id"]
    app.state.store.heartbeat = lambda *a, **k: False  # задачу «забрали»
    app.state.run_pending()
    j = app.state.store.get_job(jid)
    assert j["status"] == "rendering"  # ни done, ни cancelled: исход запишет тот, кто ведёт задачу
    assert not app.state.store.video_path(pid)


def test_in_process_workers_and_api(tmp_path):
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False)
    c = TestClient(app)
    st = app.state.store
    pid = st.create_project(title="без сценария")["id"]
    jobs = [st.enqueue(pid)["id"] for _ in range(3)]
    stop = threading.Event()
    ts = app.state.work("w-test", stop, threads=2, idle=0.05)
    for _ in range(100):
        if all(st.get_job(j)["status"] == "error" for j in jobs):
            break
        time.sleep(0.05)
    assert all(st.get_job(j)["error"] == "Нет сценария" for j in jobs)
    w = c.get("/api/workers").json()
    assert w["alive"] == 1 and w["queued"] == 0
    assert w["workers"][0]["id"] == "w-test" and w["workers"][0]["threads"] == 2
    assert w["workers"][0]["jobs_done"] == 3
    stop.set()
    app.state.wake.set()
    for t in ts:
        t.join(5)
    assert not any(t.is_alive() for t in ts)


def test_worker_main_stops_on_event(tmp_path):
    stop = threading.Event()
    data = tmp_path / "data"
    sd = Store(data / "clipfactory.sqlite3")
    pid2 = sd.create_project(title="x")["id"]
    jid = sd.enqueue(pid2)["id"]
    t = threading.Thread(target=worker_main, args=(["--data", str(data), "--id", "w-main"], stop))
    t.start()
    for _ in range(100):
        if sd.get_job(jid)["status"] == "error":
            break
        time.sleep(0.05)
    assert sd.get_job(jid)["worker"] == "w-main"
    stop.set()
    t.join(10)
    assert not t.is_alive() and sd.workers() == []


def test_parse_args():
    a = parse(["--threads", "2", "--kinds", "preview"])
    assert a.threads == 2 and a.kinds == ["preview"]
    assert parse([]).kinds is None


def test_worker_process_sigterm(tmp_path):
    sd = Store(tmp_path / "clipfactory.sqlite3")
    pid = sd.create_project(title="x")["id"]
    jid = sd.enqueue(pid)["id"]
    env = {**os.environ, "PYTHONPATH": str(CORE)}
    win = sys.platform == "win32"
    # на Windows SIGTERM — это TerminateProcess (код 1 без очистки); мягкая остановка там — Ctrl+Break
    # процессу в своей группе
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if win else 0
    proc = subprocess.Popen([sys.executable, "-m", "clipfactory", "worker", "--data", str(tmp_path)], env=env,
                            cwd=CORE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags)
    try:
        for _ in range(600):
            if sd.get_job(jid)["status"] == "error":
                break
            time.sleep(0.05)
        assert sd.get_job(jid)["error"] == "Нет сценария"
        assert len(sd.workers()) == 1
        proc.send_signal(signal.CTRL_BREAK_EVENT if win else signal.SIGTERM)
        assert proc.wait(20) == 0
        assert sd.workers() == []
    finally:
        if proc.poll() is None:
            proc.kill()
