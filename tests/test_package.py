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


def test_corrupt_journal_payload_cannot_be_used_for_cleanup(tmp_path):
    import pytest

    from custom_components.alphaess_system import journal

    path = tmp_path / "state.json"
    path.write_text(
        json.dumps(
            {
                "phase": "accepted",
                "action": "charge",
                "start": "2026-12-17T10:15:00+10:30",
                "end": "2026-12-17T10:30:00+10:30",
                "payload": {},
            }
        )
    )
    with pytest.raises((ValueError, KeyError)):
        journal.load(path)


def test_hybrid_runtime_allowlist_includes_portal_modules_and_license():
    assert {"portal.py", "portal_monitor.py", "PORTAL_LICENSE"} <= set(build_release.RUNTIME_FILES)
