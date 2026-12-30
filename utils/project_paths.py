from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SIBLING_RUNTIME = PROJECT_ROOT.parent / "MMADS_runtime"
RUNTIME_ROOT = SIBLING_RUNTIME if SIBLING_RUNTIME.is_dir() else PROJECT_ROOT


def local_file(relative_path):
    """Support both the original self-contained layout and sibling runtime files."""
    in_project = PROJECT_ROOT / relative_path
    return in_project if in_project.is_file() else RUNTIME_ROOT / relative_path
