"""A copy of the meeting being edited, kept apart from the saved files, to bring it back after a crash.

One file in the settings folder. It is written whole or not at all, and never touches the meeting's
own folder: the saved meeting stays as the person saved it until they choose to save again."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, fields
from pathlib import Path

from main import CONFIG_DIR
from models import Article, Meeting, Member

RECOVERY_FILE = CONFIG_DIR / "recovery.json"


def _build(cls, data):
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in (data or {}).items() if k in known})


def save_recovery(meeting: Meeting, loaded_path: Path | None) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"saved_at": time.time(), "path": str(loaded_path) if loaded_path else None, "meeting": asdict(meeting)}
    temporary = RECOVERY_FILE.with_name(RECOVERY_FILE.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, RECOVERY_FILE)


def load_recovery() -> tuple[Meeting, Path | None, float] | None:
    """(the meeting, the folder it was opened from or None, when the copy was made); None if there is none, or it is not readable."""
    try:
        payload = json.loads(RECOVERY_FILE.read_text(encoding="utf-8"))
        data = payload["meeting"]
        meeting = _build(Meeting, {k: v for k, v in data.items() if k not in ("members", "articles")})
        meeting.members = [_build(Member, m) for m in data.get("members", [])]
        meeting.articles = [_build(Article, a) for a in data.get("articles", [])]
        path = Path(payload["path"]) if payload.get("path") else None
        return meeting, path, float(payload.get("saved_at", 0.0))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def clear_recovery() -> None:
    try:
        RECOVERY_FILE.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass
