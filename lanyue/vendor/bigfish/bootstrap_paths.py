"""Lanyue's import adapter for the bundled, domain-organized feature modules.

Only the current worker process is affected. No filesystem writes or account
configuration are performed as part of registration.
"""
from pathlib import Path
import sys

ROOT = str(Path(__file__).resolve().parent)
DOMAIN_ROOT = "features"
PACKAGE_DIRS = {"pypomelo"}


def domain_dirs():
    base = Path(ROOT) / DOMAIN_ROOT
    return [f"{DOMAIN_ROOT}/{p.name}" for p in sorted(base.iterdir())
            if p.is_dir() and not p.name.startswith("__")
            and p.name not in PACKAGE_DIRS and any(p.glob("*.py"))]


def domain_paths():
    return [str(Path(ROOT) / DOMAIN_ROOT),
            *(str(Path(ROOT) / name) for name in domain_dirs())]


def install(extra=()):
    paths = list(dict.fromkeys([ROOT, *map(str, extra), *domain_paths()]))
    sys.path[:] = [*paths, *(p for p in sys.path if p not in paths)]


def script_path(script):
    name = Path(str(script)).name
    for base in (ROOT, *domain_paths()):
        candidate = Path(base) / name
        if candidate.is_file():
            return str(candidate)
    return None


install()
