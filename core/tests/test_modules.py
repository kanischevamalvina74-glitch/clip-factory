import sys
import threading
import time

from fastapi.testclient import TestClient

from clipfactory.main import create_app
from clipfactory.modules import (
    Installer,
    ModuleSpec,
    PythonFinder,
    _py_tag,
    find_python,
    modules_dir,
    register_module,
    registered,
)


def test_modules_dir_on_path(tmp_path):
    create_app(tmp_path, start_worker=False)
    d = modules_dir(tmp_path)
    assert d.is_dir()
    assert str(d) in sys.path


def test_modules_api_reports_missing(tmp_path):
    register_module(ModuleSpec(id="test-missing", name="Нет такого", purpose="тест",
                               imports=["clipfactory_no_such_module_xyz"], pip=["nope"]))
    register_module(ModuleSpec(id="test-present", name="Есть", purpose="тест", imports=["json"]))
    c = TestClient(create_app(tmp_path, start_worker=False))
    r = c.get("/api/modules")
    assert r.status_code == 200
    body = r.json()
    ids = {m["id"]: m for m in body["modules"]}
    assert "torch" in ids
    assert ids["test-present"]["installed"] is True
    assert "install" not in ids["test-present"]
    miss = ids["test-missing"]
    assert miss["installed"] is False
    assert miss["missing"] == ["clipfactory_no_such_module_xyz"]
    assert "nope" in miss["install"]["command"]
    assert "test-missing" in body["missing"]
    assert c.get("/api/modules/test-present").json()["installed"] is True
    assert c.get("/api/modules/unknown-id").status_code == 404


def test_module_found_in_modules_dir(tmp_path):
    c = TestClient(create_app(tmp_path, start_worker=False))
    register_module(ModuleSpec(id="test-dropin", name="Дроп", purpose="тест", imports=["cf_dropin_pkg"]))
    assert c.get("/api/modules/test-dropin").json()["installed"] is False
    pkg = modules_dir(tmp_path) / "cf_dropin_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("X = 1\n")
    assert c.get("/api/modules/test-dropin").json()["installed"] is True
    assert any(s.id == "test-dropin" for s in registered())


# ---------- установка из приложения ----------


class _Done:
    def __init__(self, code, out=""):
        self.returncode, self.stdout = code, out


def test_find_python_picks_matching_version():
    calls = []

    def runner(argv):
        calls.append(argv[0])
        if argv[0] == "old":
            return _Done(0, "3.9\n")
        if argv[0] == "nopip":
            return _Done(1, "")
        if argv[0] == "missing":
            raise FileNotFoundError
        return _Done(0, _py_tag() + "\n")

    assert find_python(runner, [["missing"], ["old"], ["nopip"], ["py", "-x"], ["late"]]) == ["py", "-x"]
    assert "late" not in calls
    assert find_python(runner, [["old"]]) is None


class FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = iter(line + "\n" for line in lines)
        self._code = code
        self.killed = False

    def wait(self):
        return self._code

    def kill(self):
        self.killed = True


def _installer(tmp_path, procs, python=("py", "-3.12")):
    argvs = []

    def popen(cmd, **kw):
        argvs.append(cmd)
        return procs.pop(0)

    inst = Installer(tmp_path, PythonFinder(lambda: list(python) if python else None), popen=popen)
    return inst, argvs


def test_install_runs_pip_steps_into_modules_dir(tmp_path):
    spec = ModuleSpec(id="t-two", name="Два шага", purpose="тест", imports=["json"],
                      pip_steps=[(["a==1"], ["--index-url", "X"]), (["b"], [])])
    inst, argvs = _installer(tmp_path, [
        FakeProc(["Collecting a==1", "Downloading a-1.whl (10 MB)", "Successfully installed a-1"]),
        FakeProc(["Installing collected packages: b", "Successfully installed b"]),
    ])
    st = inst.start(spec, wait=True)
    assert st["status"] == "done" and st["step"] == 2 and st["steps"] == 2
    assert st["needs_restart"] is False
    assert argvs[0][:6] == ["py", "-3.12", "-m", "pip", "install", "--target"]
    assert argvs[0][6] == str(modules_dir(tmp_path))
    assert argvs[0][-3:] == ["a==1", "--index-url", "X"]
    assert argvs[1][-1] == "b"
    assert "Successfully installed b" in st["log"]


def test_install_error_shows_pip_message(tmp_path):
    spec = ModuleSpec(id="t-err", name="Ошибка", purpose="тест", imports=["cf_never"], pip=["cf_never"])
    inst, _ = _installer(tmp_path, [FakeProc(["Collecting cf_never",
                                              "ERROR: No matching distribution found for cf_never"], code=1)])
    st = inst.start(spec, wait=True)
    assert st["status"] == "error"
    assert "No matching distribution" in st["error"]


def test_install_without_python_is_409(tmp_path):
    inst, _ = _installer(tmp_path, [], python=None)
    register_module(ModuleSpec(id="t-nopy", name="Без питона", purpose="тест", imports=["cf_never2"], pip=["x"]))
    c = TestClient(create_app(tmp_path, start_worker=False, module_installer=inst))
    body = c.get("/api/modules").json()
    m = next(x for x in body["modules"] if x["id"] == "t-nopy")
    assert m["install"]["auto_install"] is False
    r = c.post("/api/modules/t-nopy/install")
    assert r.status_code == 409 and "python.org" in r.json()["detail"]
    assert c.get("/api/modules/install").json()["status"] == "idle"
    assert c.post("/api/modules/nope-id/install").status_code == 404


def test_install_api_and_auto_flag(tmp_path):
    inst, _ = _installer(tmp_path, [FakeProc(["Successfully installed x"])])
    register_module(ModuleSpec(id="t-api", name="API", purpose="тест", imports=["cf_never3"], pip=["x"]))
    c = TestClient(create_app(tmp_path, start_worker=False, module_installer=inst))
    m = c.get("/api/modules/t-api").json()
    assert m["install"]["auto_install"] is True
    assert c.post("/api/modules/t-api/install").status_code == 200
    for _ in range(50):
        st = c.get("/api/modules/install").json()
        if st["status"] != "running":
            break
        time.sleep(0.02)
    assert st["status"] == "done" and st["module"] == "t-api"
    assert st["needs_restart"] is True   # cf_never3 так и не импортируется


def test_cancel_kills_pip(tmp_path):
    gate = threading.Event()

    class SlowProc(FakeProc):
        def __init__(self):
            super().__init__([])
            self.stdout = self._lines()

        def _lines(self):
            yield "Collecting big\n"
            gate.wait(2)

        def kill(self):
            self.killed = True
            gate.set()

    proc = SlowProc()
    inst, _ = _installer(tmp_path, [proc])
    spec = ModuleSpec(id="t-cancel", name="Отмена", purpose="тест", imports=["cf_never4"], pip=["big"])
    inst.start(spec)
    for _ in range(100):
        if inst._proc is not None:
            break
        time.sleep(0.01)
    inst.cancel()
    for _ in range(100):
        if inst.state()["status"] != "running":
            break
        time.sleep(0.01)
    assert proc.killed and inst.state()["status"] == "cancelled"
