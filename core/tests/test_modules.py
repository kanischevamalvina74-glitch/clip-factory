import sys

from fastapi.testclient import TestClient

from clipfactory.main import create_app
from clipfactory.modules import ModuleSpec, modules_dir, register_module, registered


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
    assert {"torch", "silero-stress", "mediapipe"} <= set(ids)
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
