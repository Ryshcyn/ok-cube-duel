"""Package and optionally install ok_cube_duel into OK-WW's working/ok_import directory."""
import argparse
import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_SRC = ROOT / "ok_cube_duel"
DEFAULT_OK_IMPORT = Path(r"D:\ok-ww\data\apps\ok-ww\working\ok_import")

EXCLUDE_DIRS = {"__pycache__", ".pytest_cache"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}


def iter_plugin_files(src: Path):
    for p in sorted(src.rglob("*")):
        if not p.is_file():
            continue
        if any(part in EXCLUDE_DIRS for part in p.parts):
            continue
        if p.suffix in EXCLUDE_SUFFIXES:
            continue
        yield p


def build_zip(out_dir: Path) -> Path:
    manifest = json.loads((PLUGIN_SRC / "manifest.json").read_text(encoding="utf-8"))
    version = manifest.get("version", "0.1.0")
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"ok-cube-duel-{version}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in iter_plugin_files(PLUGIN_SRC):
            arcname = file_path.relative_to(PLUGIN_SRC).as_posix()
            zf.write(file_path, arcname)
    print(f"Built archive: {zip_path} ({zip_path.stat().st_size} bytes)")
    return zip_path


def install_to_ok_import(ok_import_dir: Path, keep_backup: bool = False) -> Path:
    manifest = json.loads((PLUGIN_SRC / "manifest.json").read_text(encoding="utf-8"))
    plugin_id = manifest["file_name"]
    target = ok_import_dir / plugin_id
    ok_import_dir.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if keep_backup:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup = ok_import_dir / f"{plugin_id}.bak-{ts}"
            shutil.move(str(target), str(backup))
            print(f"Backed up previous install to: {backup}")
        else:
            shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    for file_path in iter_plugin_files(PLUGIN_SRC):
        rel = file_path.relative_to(PLUGIN_SRC)
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file_path, dest)
    print(f"Installed plugin to: {target}")
    return target


def main():
    parser = argparse.ArgumentParser(description="Build and install ok_cube_duel plugin")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--install", action="store_true", help="Install directly to OK-WW ok_import")
    parser.add_argument("--backup", action="store_true", help="Keep timestamped backup folder in ok_import")
    parser.add_argument("--ok-import", type=Path, default=DEFAULT_OK_IMPORT)
    args = parser.parse_args()
    build_zip(args.dist)
    if args.install:
        install_to_ok_import(args.ok_import, keep_backup=args.backup)


if __name__ == "__main__":
    main()
