import json
from zipfile import ZipFile

from scripts import build_release


def test_package_excludes_unexpected_runtime_json_and_private_files(tmp_path, monkeypatch):
    component = tmp_path / "custom_components/alphaess_system"
    component.mkdir(parents=True)
    (component / "manifest.json").write_text(json.dumps({"version": "0.1.0"}))
    (component / "__init__.py").write_text('"""Test component."""')
    (component / "credentials.json").write_text('{"app_secret":"PRIVATE_SENTINEL"}')
    for name in ("README.md", "LICENSE", "hacs.json"):
        (tmp_path / name).write_text("test")
    monkeypatch.setattr(build_release, "ROOT", tmp_path)
    monkeypatch.setattr(build_release, "COMPONENT", component)
    artifact = build_release.build()
    with ZipFile(artifact) as archive:
        assert "custom_components/alphaess_system/manifest.json" in archive.namelist()
        assert "custom_components/alphaess_system/credentials.json" not in archive.namelist()
        assert all(b"PRIVATE_SENTINEL" not in archive.read(name) for name in archive.namelist())
        assert all(name.startswith("custom_components/alphaess_system/") for name in archive.namelist())




def test_hybrid_runtime_allowlist_includes_portal_modules_and_license():
    assert {"portal.py", "portal_monitor.py", "PORTAL_LICENSE"} <= set(build_release.RUNTIME_FILES)
    assert "dispatch.py" in build_release.RUNTIME_FILES
    assert not {"control.py", "journal.py"} & set(build_release.RUNTIME_FILES)
    assert "rolling.py" in build_release.RUNTIME_FILES
    assert "grid.py" in build_release.RUNTIME_FILES
