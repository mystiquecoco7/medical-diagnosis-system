"""Build a small source update archive for an existing MMADS installation."""
import argparse
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from utils.project_paths import RUNTIME_ROOT, local_file

SOURCE_DIRS = {"backend", "config", "docs", "frontend", "modules", "scripts", "utils"}
SOURCE_EXTENSIONS = {".py", ".vue", ".js", ".ts", ".css", ".html", ".json", ".md",
                     ".txt", ".bat", ".cmd", ".ps1", ".yaml", ".yml", ".lock"}
LOCAL_DIRS = {"node_modules", "dist", "data", "logs", "__pycache__"}
EXCLUDED = {"config/email_config.json"}


def source_paths():
    for directory, folders, files in ROOT.walk():
        folders[:] = sorted(
            name for name in folders
            if (directory != ROOT or name in SOURCE_DIRS)
            and not name.startswith(".")
            and name not in LOCAL_DIRS
            and not (directory / name).is_junction()
        )
        for name in sorted(files):
            candidate = directory / name
            path = candidate.relative_to(ROOT)
            if candidate.is_symlink() or not candidate.is_file() or path.as_posix() in EXCLUDED:
                continue
            if path.as_posix() in {".gitignore", ".env.example"} or (
                not name.startswith(".") and candidate.suffix.lower() in SOURCE_EXTENSIONS
            ):
                yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-experiment", action="store_true",
                        help="Include only the small pleural effusion comparison checkpoint.")
    parser.add_argument("--output", type=Path, help="Write to this ZIP path.")
    args = parser.parse_args()
    name = "MMADS-update-with-experiment.zip" if args.include_experiment else "MMADS-source-update.zip"
    output = args.output or RUNTIME_ROOT / ".local-run" / "packages" / name
    paths = list(source_paths())
    checkpoint = Path("models/chest_effusion_correction_cv.pt")
    if args.include_experiment and not local_file(checkpoint).is_file():
        parser.error(f"Missing {checkpoint}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, suffix=".zip", delete_on_close=False) as temporary:
        staging = Path(temporary.name)
        temporary.close()
        with ZipFile(staging, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for path in paths:
                archive.write(ROOT / path, path.as_posix())
            if args.include_experiment:
                archive.write(local_file(checkpoint), checkpoint.as_posix())
            archive.writestr(
                "SOURCE_UPDATE_README.txt",
                "MMADS source update for an existing project.\n"
                "Stop both services before extracting into the project root.\n"
                "Keep the existing models, images, fonts, dependencies, database, .env and email configuration.\n"
                "Run the root BAT to start services. Install updated dependencies as needed.\n",
            )
        with ZipFile(staging) as archive:
            if archive.testzip() is not None:
                raise RuntimeError("Archive integrity check failed")
        staging.replace(output)
    print(f"{output}\n{len(paths) + args.include_experiment} project files, {output.stat().st_size / 1024:.1f} KiB")


if __name__ == "__main__":
    main()
