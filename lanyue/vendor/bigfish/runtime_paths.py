"""Lanyue's side-effect-free path adapter for bundled feature data.

Resolve bundled and explicitly synchronized tables without touching account
files, migrating configuration, creating directories, or searching the host's
working directory. The workbench owns its own account and data lifecycle.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_DIR = DATA_DIR = RES_DIR = BUNDLE_ROOT = str(ROOT)
CONFIG_DIR = str(ROOT / "config")
LOGS_DIR = str(ROOT / "logs")
IS_SECONDARY = False
TABLES_ROOT = "tables"
BASELINE_TABLES = "baseline"
SYNCED_TABLES = "game"
STATIC_TABLES = "static"
TABLE_FOLDERS = {
    "feature_config": (SYNCED_TABLES, BASELINE_TABLES),
    "activity_config": (SYNCED_TABLES, BASELINE_TABLES),
    "game": (SYNCED_TABLES,), "baseline": (BASELINE_TABLES,),
    "config_tables": (STATIC_TABLES,), "static": (STATIC_TABLES,),
}


def config_path(*parts):
    return str(Path(CONFIG_DIR).joinpath(*parts))


def log_path(*parts):
    return str(Path(LOGS_DIR).joinpath(*parts))


def res_path(*parts):
    return str(ROOT.joinpath(*parts))


def data_path(*parts):
    return res_path(*parts)


def search_bases():
    return (RES_DIR,)


def res_roots(*parts):
    return [res_path(*parts)]


def synced_tables_dir():
    return res_path(TABLES_ROOT, SYNCED_TABLES)


def baseline_tables_dir():
    return res_path(TABLES_ROOT, BASELINE_TABLES)


def static_tables_dir():
    return res_path(TABLES_ROOT, STATIC_TABLES)


def table_dirs(folder):
    return tuple(res_path(TABLES_ROOT, name)
                 for name in TABLE_FOLDERS.get(folder, (folder,)))


def table_dir(folder):
    candidates = table_dirs(folder)
    return next((p for p in candidates if Path(p).is_dir()), candidates[-1])


def find_table(folder, name, prefer=None):
    candidates = (*([str(prefer)] if prefer else []), *table_dirs(folder))
    for base in candidates:
        candidate = Path(base) / name
        if candidate.is_file():
            return str(candidate)
    base = next((p for p in candidates if Path(p).is_dir()), candidates[-1])
    return str(Path(base) / name)


def static_table(name):
    return find_table(STATIC_TABLES, name)
