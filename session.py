import json
from pathlib import Path
from typing import Optional

SESSIONS_FILE = Path(__file__).parent / "sessions.json"
DEFAULT_CWD = "/home/openclaw"


def _load() -> dict:
    if SESSIONS_FILE.exists():
        return json.loads(SESSIONS_FILE.read_text())
    return {}


def _save(data: dict):
    SESSIONS_FILE.write_text(json.dumps(data, indent=2))


def get_session(chat_id: int) -> dict:
    data = _load()
    return data.get(str(chat_id), {"cwd": DEFAULT_CWD, "session_id": None})


def update_session(chat_id: int, **kwargs):
    data = _load()
    key = str(chat_id)
    if key not in data:
        data[key] = {"cwd": DEFAULT_CWD, "session_id": None}
    data[key].update(kwargs)
    _save(data)


def clear_session(chat_id: int):
    update_session(chat_id, session_id=None)
