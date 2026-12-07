"""Готовые ролики в S3 (веб-версия): загрузка после рендера, временная ссылка, архив серии, удаление.
S3 подменяется moto — сеть и ключи не нужны."""
import io
import zipfile

import pytest

moto = pytest.importorskip("moto")
boto3 = pytest.importorskip("boto3")

from fastapi.testclient import TestClient  # noqa: E402

from clipfactory.blobs import Blobs, is_ref, split_ref  # noqa: E402
from clipfactory.main import create_app  # noqa: E402
from conftest import GOOD, FakeLLM  # noqa: E402
from test_api import wait_all  # noqa: E402

BUCKET = "cf-test"


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with moto.mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


def keys(client):
    return sorted(o["Key"] for o in client.list_objects_v2(Bucket=BUCKET).get("Contents", []))


def test_disabled_without_bucket(monkeypatch):
    monkeypatch.delenv("CLIPFACTORY_S3_BUCKET", raising=False)
    assert not Blobs.from_env().enabled
    assert is_ref("s3://b/k.mp4") and not is_ref("/data/renders/x.mp4") and not is_ref(None)
    assert split_ref("s3://b/a/b.mp4") == ("b", "a/b.mp4")


def test_put_fetch_url_delete(s3, tmp_path):
    b = Blobs(bucket=BUCKET, prefix="cf")
    src = tmp_path / "a.mp4"
    src.write_bytes(b"video")
    ref = b.put(src, "videos/p1-1.mp4")
    assert ref == f"s3://{BUCKET}/cf/videos/p1-1.mp4" and keys(s3) == ["cf/videos/p1-1.mp4"]
    got = b.fetch(ref, tmp_path / "cache" / "p1-1.mp4")
    assert got.read_bytes() == b"video"
    url = b.url(ref, "clip-p1.mp4")
    assert "cf/videos/p1-1.mp4" in url and "Signature" in url
    b.delete(ref)
    assert keys(s3) == []


def test_render_goes_to_s3(s3, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPFACTORY_S3_BUCKET", BUCKET)
    app = create_app(tmp_path, llm_factory=lambda: FakeLLM([GOOD]), start_worker=False, render_scale=0.25)
    c = TestClient(app)
    sr = c.post("/api/series", json={"theme": "Факты о сне", "count": 1, "length_s": 10}).json()
    pid = wait_all(c, sr["id"])[0]["id"]
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    st = app.state.store
    ref = st.video_path(pid)
    assert is_ref(ref) and keys(s3) == [split_ref(ref)[1]]
    p = c.get(f"/api/projects/{pid}").json()
    assert p["status"] == "done" and p["has_video"] and p["video_mtime"]

    # скачивание — временная ссылка на бакет, а не файл через сервер
    r = c.get(f"/api/projects/{pid}/video", follow_redirects=False)
    assert r.status_code == 307 and split_ref(ref)[1] in r.headers["location"]

    # архив серии подтягивает ролик из S3
    assert c.get(f"/api/series/{sr['id']}/export").json()["ready"] == 1
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/series/{sr['id']}/export.zip").content))
    mp4 = [n for n in z.namelist() if n.endswith(".mp4")]
    assert len(mp4) == 1 and z.read(mp4[0])[4:8] == b"ftyp"

    # повторный рендер заменяет объект, старый удаляется
    c.post(f"/api/projects/{pid}/render")
    app.state.run_pending()
    assert len(keys(s3)) == 1

    # удаление ролика убирает его и из бакета
    assert c.delete(f"/api/projects/{pid}").status_code == 200
    assert keys(s3) == []
