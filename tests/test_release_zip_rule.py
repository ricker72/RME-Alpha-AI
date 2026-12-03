from __future__ import annotations

import hashlib
import zipfile

from scripts.build import build_release


def test_release_zip_and_sha256_on_desktop(tmp_path, monkeypatch):
    user_dir = tmp_path / "RME Alpha AI"
    (user_dir / "sub").mkdir(parents=True)
    (user_dir / "app.exe").write_bytes(b"fake-exe")
    (user_dir / "sub" / "data.txt").write_text("hello", encoding="utf-8")
    monkeypatch.setenv("RME_RELEASE_ZIP_DIR", str(tmp_path / "Desktop"))

    zip_path, digest = build_release._package_user_release_zip(user_dir)

    assert zip_path.name == "RME.Alpha.AI.zip"
    assert zip_path.parent == tmp_path / "Desktop"
    expected = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    assert digest == expected
    sidecar = tmp_path / "Desktop" / "RME.Alpha.AI.zip.sha256"
    assert sidecar.read_text(encoding="ascii") == f"{expected}  RME.Alpha.AI.zip"
    with zipfile.ZipFile(zip_path) as archive:
        assert sorted(archive.namelist()) == [
            "RME Alpha AI/app.exe",
            "RME Alpha AI/sub/data.txt",
        ]


def test_release_zip_defaults_to_user_dir_parent(tmp_path, monkeypatch):
    monkeypatch.delenv("RME_RELEASE_ZIP_DIR", raising=False)
    user_dir = tmp_path / "RME Alpha AI"
    user_dir.mkdir()
    (user_dir / "app.exe").write_bytes(b"x")

    zip_path, _digest = build_release._package_user_release_zip(user_dir)

    assert zip_path == tmp_path / "RME.Alpha.AI.zip"


def test_spec_bundles_release_notes():
    from pathlib import Path
    spec = Path("rme_workspace.spec").read_text(encoding="utf-8")
    assert "ReleaseNotes.md" in spec

def test_deploy_extracts_release_notes_from_internal(tmp_path, monkeypatch):
    import shutil
    product = tmp_path / 'dist' / 'RME_Alpha_AI'
    (product / '_internal').mkdir(parents=True)
    (product / '_internal' / 'ReleaseNotes.md').write_text('# notes', encoding='utf-8')
    (product / 'RME_Alpha_AI.exe').write_bytes(b'exe')
    user_dir = tmp_path / 'user'
    user_dir.mkdir()
    monkeypatch.setattr(build_release, 'CURRENT_DIST', tmp_path / 'dist')
    monkeypatch.setenv('RME_USER_INSTALL_DIR', str(user_dir))
    assert build_release._deploy_user_build() == user_dir
    assert (user_dir / 'ReleaseNotes.md').read_text(encoding='utf-8') == '# notes'
    assert (user_dir / 'RME_Alpha_AI.exe').is_file()
