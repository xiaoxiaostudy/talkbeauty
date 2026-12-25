"""Persistent user beauty profiles stored under ~/.talkbeauty/.

Layout:
    ~/.talkbeauty/config.json              {"default_profile": "default"}
    ~/.talkbeauty/profiles/<name>.json     one saved profile per file

Set TALKBEAUTY_HOME to relocate the directory (useful for tests / portable installs).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from .config import BeautyParams

PROFILE_FORMAT_VERSION = 1
_NAME_RE = re.compile(r"^[\w\-\u4e00-\u9fff][\w\-. \u4e00-\u9fff]{0,63}$")


class ProfileNotFound(FileNotFoundError):
    pass


def home_dir() -> Path:
    env = os.environ.get("TALKBEAUTY_HOME")
    return Path(env).expanduser() if env else Path.home() / ".talkbeauty"


def profiles_dir() -> Path:
    return home_dir() / "profiles"


def config_path() -> Path:
    return home_dir() / "config.json"


def validate_name(name: str) -> str:
    name = (name or "").strip()
    if not name or not _NAME_RE.match(name) or name in (".", ".."):
        raise ValueError(
            f"Invalid profile name {name!r}. Use letters, digits, Chinese characters, '-', '_' (max 64 chars)."
        )
    return name


def profile_path(name: str) -> Path:
    return profiles_dir() / f"{validate_name(name)}.json"


def _read_config() -> Dict[str, Any]:
    p = config_path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _write_config(data: Dict[str, Any]) -> None:
    home_dir().mkdir(parents=True, exist_ok=True)
    tmp = config_path().with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(config_path())


def list_profiles() -> List[str]:
    d = profiles_dir()
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.json") if p.is_file())


def get_default_name() -> str:
    """Return the configured default profile name (falls back to 'default')."""
    name = _read_config().get("default_profile")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return "default"


def has_profile(name: Optional[str] = None) -> bool:
    try:
        return profile_path(name or get_default_name()).is_file()
    except ValueError:
        return False


def load_profile(name: Optional[str] = None) -> Dict[str, Any]:
    """Load a profile document. Raises ProfileNotFound if it does not exist."""
    name = validate_name(name or get_default_name())
    p = profile_path(name)
    if not p.is_file():
        raise ProfileNotFound(str(p))
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Profile {p} is not a JSON object")
    return data


def load_profile_params(name: Optional[str] = None) -> BeautyParams:
    return BeautyParams.from_dict(load_profile(name))


def save_profile(
    name: str,
    params: BeautyParams | Dict[str, Any],
    source: str = "cli",
    note: Optional[str] = None,
    make_default: bool = False,
) -> Dict[str, Any]:
    """Write ~/.talkbeauty/profiles/<name>.json and return the saved document."""
    name = validate_name(name)
    if isinstance(params, dict):
        params = BeautyParams.from_dict(params)
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    p = profile_path(name)
    created = now
    if p.is_file():
        try:
            created = json.loads(p.read_text(encoding="utf-8")).get("created_at", now)
        except Exception:
            pass
    doc: Dict[str, Any] = {
        "format_version": PROFILE_FORMAT_VERSION,
        "name": name,
        "created_at": created,
        "updated_at": now,
        "source": source,
        "params": params.to_dict(),
    }
    if note:
        doc["note"] = note
    profiles_dir().mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)

    # Only an explicit request changes which profile is the default; the implicit
    # default name is "default" (see get_default_name) until set-default is used.
    if make_default:
        cfg = _read_config()
        cfg["default_profile"] = name
        _write_config(cfg)
    return doc


def set_default(name: str) -> str:
    name = validate_name(name)
    if not profile_path(name).is_file():
        raise ProfileNotFound(str(profile_path(name)))
    cfg = _read_config()
    cfg["default_profile"] = name
    _write_config(cfg)
    return name


def delete_profile(name: str) -> None:
    p = profile_path(name)
    if not p.is_file():
        raise ProfileNotFound(str(p))
    p.unlink()


def summary() -> Dict[str, Any]:
    default = get_default_name()
    names = list_profiles()
    return {
        "home": str(home_dir()),
        "default_profile": default,
        "default_exists": default in names,
        "profiles": [
            {"name": n, "is_default": n == default, "path": str(profile_path(n))}
            for n in names
        ],
    }
