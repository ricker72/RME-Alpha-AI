"""Build the current Workspace release without retaining stale artifacts."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from scripts.build.github_release_text import build_github_text
from scripts.build.release_version import recommendation_text, recommend_next


ROOT = Path(__file__).resolve().parents[2]
STAGING_BUILD = ROOT / ".rme_build_staging"
STAGING_DIST = ROOT / ".rme_dist_staging"
CURRENT_DIST = ROOT / "dist_current"
PRODUCT_NAME = "RME_Alpha_AI"
EXPECTED_EXE = STAGING_DIST / PRODUCT_NAME / f"{PRODUCT_NAME}.exe"
DEFAULT_USER_INSTALL_DIR = (
    Path.home() / "OneDrive" / "Desktop" / "RME Alpha AI"
)
# Generated files refreshed on every user deploy; anything else in the user
# folder (e.g. MANUAL_USUARIO.md) is preserved. The GitHub commit text stays
# in dist_current only — it is a publishing helper, not user payload.
DEPLOY_GENERATED = (
    f"{PRODUCT_NAME}.exe",
    "RMEUpdater.exe",
    "_internal",
    "RELEASE_VERSION_RECOMMENDATION.txt",
    "ReleaseNotes.md",
)


def _safe_remove(path: Path, *, required: bool = True) -> bool:
    resolved = path.resolve()
    resolved.relative_to(ROOT)
    for attempt in range(8):
        try:
            if resolved.is_dir():
                shutil.rmtree(resolved)
            elif resolved.exists():
                resolved.unlink()
            return True
        except OSError:
            if attempt == 7:
                if required:
                    raise
                return False
            time.sleep(0.5 * (attempt + 1))
    return False


def _remove_staging() -> None:
    _safe_remove(STAGING_BUILD)
    _safe_remove(STAGING_DIST)


def _remove_previous_artifacts() -> None:
    for path in ROOT.iterdir():
        if not path.is_dir() or path in {STAGING_BUILD, STAGING_DIST}:
            continue
        if path.name.startswith(("build", "dist")):
            _safe_remove(path)
    for pattern in ("build*.log", "dist*.log"):
        for path in ROOT.glob(pattern):
            _safe_remove(path, required=False)
    for path in sorted(ROOT.rglob("__pycache__"), key=lambda item: len(item.parts), reverse=True):
        if CURRENT_DIST not in path.parents:
            _safe_remove(path)



def _generate_matrix_snapshot() -> None:
    """Create the source snapshot required by Matrix Audit in frozen builds."""
    code = (
        "from pathlib import Path; "
        "from workspace_core.matrix_audit import scan_codebase, save_snapshot; "
        "root=Path.cwd(); report=scan_codebase(root); "
        "assert report.files_scanned > 0, 'Matrix Audit source scan returned zero files'; "
        "print(save_snapshot(report))"
    )
    subprocess.run((sys.executable, "-c", code), cwd=ROOT, check=True)

def _prepare_experience_seed() -> Path | None:
    """Zip the curated experience DB for the user build (deleted after).

    The frozen app restores RME_PLANNER_EXPERIENCE.sqlite3 from this zip on
    first Planner use (see PlannerDatabaseApplication); shipping the zip
    instead of the raw DB keeps the download small. The zip keeps its final
    member name so PyInstaller bundles it under that name.
    """
    import tempfile
    import zipfile

    agent_root = Path(os.environ.get(
        "RME_AGENT_CORE_PATH",
        Path.home() / "OneDrive" / "Documentos" / "GitHub" / "agente_rme",
    )).resolve()
    source = agent_root / "exports" / "planner_knowledge" / "RME_PLANNER_EXPERIENCE.sqlite3"
    if not source.is_file():
        print("Experience seed missing; user build ships without it.", file=sys.stderr)
        return None
    staging = Path(tempfile.mkdtemp(prefix="rme_exp_seed_"))
    tmp = staging / "RME_PLANNER_EXPERIENCE.sqlite3.zip"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(source, "RME_PLANNER_EXPERIENCE.sqlite3")
    print(f"Experience seed: {source} -> {tmp}")
    return tmp


def _package_user_release_zip(user_dir: Path) -> tuple[Path, str]:
    """Regla de releases de usuario: RME.Alpha.AI.zip + .sha256 en el Escritorio.

    Comprime la instalacion recien desplegada (carpeta "RME Alpha AI" como
    raiz del zip) en el Escritorio para subirla a GitHub Releases junto a
    su SHA256. Devuelve (ruta del zip, digest hex en minusculas).
    """
    import hashlib
    import zipfile

    override = os.environ.get("RME_RELEASE_ZIP_DIR", "").strip()
    desktop = Path(override).expanduser() if override else user_dir.parent
    desktop.mkdir(parents=True, exist_ok=True)
    zip_path = desktop / "RME.Alpha.AI.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(user_dir.rglob("*")):
            if path.is_dir():
                continue
            archive.write(path, Path(user_dir.name) / path.relative_to(user_dir))
    digest = hashlib.sha256()
    with zip_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    hex_digest = digest.hexdigest().lower()
    (desktop / "RME.Alpha.AI.zip.sha256").write_text(
        f"{hex_digest}  RME.Alpha.AI.zip", encoding="ascii")
    return zip_path, hex_digest


def _deploy_user_build() -> Path:
    """Replace the clean user install with the freshly promoted product.

    Only DEPLOY_GENERATED entries are replaced; user-side extras
    (MANUAL_USUARIO.md, configs) are preserved. Returns the user dir.
    """
    override = os.environ.get("RME_USER_INSTALL_DIR", "").strip()
    user_dir = Path(override).expanduser() if override else DEFAULT_USER_INSTALL_DIR
    if not user_dir.is_dir():
        raise SystemExit(f"User install dir not found: {user_dir}")
    product = CURRENT_DIST / PRODUCT_NAME
    for name in DEPLOY_GENERATED:
        target = user_dir / name
        source = product / name
        if name == "ReleaseNotes.md" and not source.exists():
            source = product / "_internal" / name
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
        if source.exists():
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
    return user_dir


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Build the current Workspace release.")
    parser.add_argument(
        "--deploy-user",
        action="store_true",
        help="Also refresh the clean user install after promotion.",
    )
    args = parser.parse_args()
    deploy_user = bool(args.deploy_user or os.environ.get("RME_DEPLOY_USER", "").strip().lower() in {"1", "true", "yes", "on"})
    current_release = os.environ.get("RME_CURRENT_RELEASE_VERSION", "v1.0.0-alpha.2")
    recommended_release = recommend_next(current_release)
    print(f"Recommended user release tag: {recommended_release}")
    _remove_staging()
    seed_zip: Path | None = None
    try:
        seed_zip = _prepare_experience_seed()
        if seed_zip is not None:
            os.environ["RME_EXPERIENCE_SEED_ZIP"] = str(seed_zip)
        _generate_matrix_snapshot()
        command = (
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(STAGING_DIST),
            "--workpath",
            str(STAGING_BUILD),
            str(ROOT / "rme_workspace.spec"),
        )
        try:
            completed = subprocess.run(command, cwd=ROOT, check=False)
            if completed.returncode != 0 or not EXPECTED_EXE.is_file():
                print("Build failed; the current product was preserved.", file=sys.stderr)
                return completed.returncode or 1

            _remove_previous_artifacts()
            STAGING_DIST.replace(CURRENT_DIST)
            # Qt probes this deployment-local directory before falling back to the
            # Windows font database.  Keep it present in every promoted release so
            # packaged starts do not emit QFontDatabase deployment warnings.
            (CURRENT_DIST / PRODUCT_NAME / "_internal" / "PySide6" / "lib" / "fonts").mkdir(
                parents=True,
                exist_ok=True,
            )
            (CURRENT_DIST / PRODUCT_NAME / "RELEASE_VERSION_RECOMMENDATION.txt").write_text(
                recommendation_text(current_release) + "\n",
                encoding="utf-8",
            )
            (CURRENT_DIST / PRODUCT_NAME / "GITHUB_COMMIT_SUMMARY_DESCRIPTION.md").write_text(
                build_github_text(recommended_release, ROOT / "ReleaseNotes.md"),
                encoding="utf-8",
            )
            print(f"Current product: {CURRENT_DIST / PRODUCT_NAME / f'{PRODUCT_NAME}.exe'}")
            print(f"Recommended next publication: {recommended_release}")
            print(f"GitHub commit text: {CURRENT_DIST / PRODUCT_NAME / 'GITHUB_COMMIT_SUMMARY_DESCRIPTION.md'}")
            if deploy_user:
                user_dir = _deploy_user_build()
                print(f"User install refreshed: {user_dir}")
                zip_path, zip_sha256 = _package_user_release_zip(user_dir)
                print(f"Release zip: {zip_path}")
                print(f"Release SHA256: {zip_sha256}")
            return 0
        finally:
            _safe_remove(STAGING_BUILD, required=False)
            if STAGING_DIST.exists():
                _safe_remove(STAGING_DIST, required=False)
    finally:
        if seed_zip is not None:
            try:
                shutil.rmtree(seed_zip.parent, ignore_errors=True)
            except OSError:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
