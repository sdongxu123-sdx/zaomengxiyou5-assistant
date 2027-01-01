"""Persist standalone task progress using the same scoped execution log as daily runs."""
from .engine import redact_text

def log_operation(storage, record, label, text, *, level="info", task_kind=None):
    message = redact_text(text, 3900)
    if not message:
        return
    try:
        storage.append_log(level, str(label) + " · " + message, record.get("id"),
                           scope=record.get("scope"), task_kind=task_kind)
    except OSError:
        # A logging problem is not a game result and must not replay a write.
        return
