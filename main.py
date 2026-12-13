import argparse
import importlib.metadata
import json
import os
import platform
import shutil
import tomllib
from pathlib import Path

import platformdirs


APP_NAME = "meeting-minutes"
APP_DISPLAY_NAME = "محاضر الاجتماعات"
APP_TAGLINE = "تسجيل وتلخيص محاضر الاجتماعات"
APP_REPO_URL = "https://github.com/nashamri/meeting-minutes"

CONFIG_DIR = Path(platformdirs.user_config_dir(APP_NAME))
CONFIG_FILE = CONFIG_DIR / "config.json"

VALID_THEMES = ("light", "dark")
VALID_LOOKS = ("flat", "glass", "native")  # how the controls look: Raven flat, Raven glass, or the system's
# Body and title share the same font catalog. Stored as the Typst family
# name; UI maps to friendly labels via FONT_LABELS.
VALID_FONTS = (
    "Adobe",
    "Calibri",
    "Sultan_medium/ghayaty2020",
    "Almudid",
    "Sakkal Majalla",
)
FONT_LABELS = {
    "Adobe": "Adobe",
    "Calibri": "Calibri",
    "Sultan_medium/ghayaty2020": "Sultan",
    "Almudid": "Almudid",
    "Sakkal Majalla": "Sakkal Majalla",
}
# The font of the app itself: key -> (label, regular, bold), the files relative to assets/.
UI_FONTS = {
    "plex": ("IBM Plex Sans Arabic", "ui_fonts/IBMPlexSansArabic-Regular.ttf", "ui_fonts/IBMPlexSansArabic-SemiBold.ttf"),
    "noto-sans": ("Noto Sans Arabic", "ui_fonts/NotoSansArabic-Regular.ttf", "ui_fonts/NotoSansArabic-SemiBold.ttf"),
    "noto-naskh": ("Noto Naskh Arabic", "ui_fonts/NotoNaskhArabic-Regular.ttf", "ui_fonts/NotoNaskhArabic-SemiBold.ttf"),
    "calibri": ("Calibri", "typst_fonts/Calibri_Regular.ttf", "typst_fonts/Calibri_Bold.ttf"),
}
DEFAULT_UI_FONT = "plex"
DEFAULT_FONT = "Adobe"
DEFAULT_TITLE_FONT = "Sultan_medium/ghayaty2020"
MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 24
DEFAULT_FONT_SIZE = 14
DEFAULT_TITLE_SIZE = 11

DEFAULT_MEETINGS_ROOT = Path(platformdirs.user_documents_dir()) / "محاضر الاجتماعات"


def _load_config() -> dict:
    if not CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except OSError:
        return {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        _keep_broken_config()
        return {}
    return data if isinstance(data, dict) else {}


def _keep_broken_config() -> None:
    """A file that cannot be read is copied aside before the next save replaces it: the templates in it are not lost."""
    try:
        aside = CONFIG_FILE.with_name(f"{CONFIG_FILE.name}.broken-{int(CONFIG_FILE.stat().st_mtime)}")
        if not aside.exists():
            shutil.copy2(CONFIG_FILE, aside)
    except OSError:
        pass


def _save_config(data: dict) -> None:
    """Written to a file beside it and then moved over it: a crash leaves the old settings, not half of the new."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, CONFIG_FILE)


def load_theme() -> str | None:
    theme = _load_config().get("theme")
    return theme if theme in VALID_THEMES else None


def save_theme(theme: str) -> None:
    if theme not in VALID_THEMES:
        raise ValueError(f"Invalid theme {theme!r}; expected one of {VALID_THEMES}")
    data = _load_config()
    data["theme"] = theme
    _save_config(data)


def load_ui_font() -> str:
    font = _load_config().get("ui_font")
    return font if font in UI_FONTS else DEFAULT_UI_FONT


def save_ui_font(font: str) -> None:
    if font not in UI_FONTS:
        raise ValueError(f"Invalid UI font {font!r}; expected one of {tuple(UI_FONTS)}")
    data = _load_config()
    data["ui_font"] = font
    _save_config(data)


def load_look() -> str:
    look = _load_config().get("look")
    return look if look in VALID_LOOKS else "flat"


def save_look(look: str) -> None:
    if look not in VALID_LOOKS:
        raise ValueError(f"Invalid look {look!r}; expected one of {VALID_LOOKS}")
    data = _load_config()
    data["look"] = look
    _save_config(data)


def load_font() -> str:
    font = _load_config().get("font")
    return font if font in VALID_FONTS else DEFAULT_FONT


def save_font(font: str) -> None:
    if font not in VALID_FONTS:
        raise ValueError(f"Invalid font {font!r}; expected one of {VALID_FONTS}")
    data = _load_config()
    data["font"] = font
    _save_config(data)


def load_font_size() -> int:
    raw = _load_config().get("font_size")
    if isinstance(raw, (int, float)):
        size = int(raw)
        if MIN_FONT_SIZE <= size <= MAX_FONT_SIZE:
            return size
    return DEFAULT_FONT_SIZE


def save_font_size(size: int) -> None:
    size = int(size)
    if not MIN_FONT_SIZE <= size <= MAX_FONT_SIZE:
        raise ValueError(
            f"Invalid font size {size!r}; expected {MIN_FONT_SIZE}-{MAX_FONT_SIZE}"
        )
    data = _load_config()
    data["font_size"] = size
    _save_config(data)


def load_title_font() -> str:
    font = _load_config().get("title_font")
    return font if font in VALID_FONTS else DEFAULT_TITLE_FONT


def save_title_font(font: str) -> None:
    if font not in VALID_FONTS:
        raise ValueError(
            f"Invalid title font {font!r}; expected one of {VALID_FONTS}"
        )
    data = _load_config()
    data["title_font"] = font
    _save_config(data)


def load_title_size() -> int:
    raw = _load_config().get("title_size")
    if isinstance(raw, (int, float)):
        size = int(raw)
        if MIN_FONT_SIZE <= size <= MAX_FONT_SIZE:
            return size
    return DEFAULT_TITLE_SIZE


def save_title_size(size: int) -> None:
    size = int(size)
    if not MIN_FONT_SIZE <= size <= MAX_FONT_SIZE:
        raise ValueError(
            f"Invalid title size {size!r}; expected {MIN_FONT_SIZE}-{MAX_FONT_SIZE}"
        )
    data = _load_config()
    data["title_size"] = size
    _save_config(data)


def load_meetings_root() -> Path:
    raw = _load_config().get("meetings_root")
    return Path(raw).expanduser() if isinstance(raw, str) and raw else DEFAULT_MEETINGS_ROOT


def save_meetings_root(path: Path | str) -> None:
    data = _load_config()
    data["meetings_root"] = str(path)
    _save_config(data)


RECENT_MAX = 10


def load_recent_meetings() -> list[Path]:
    raw = _load_config().get("recent_meetings", [])
    if not isinstance(raw, list):
        return []
    return [Path(r) for r in raw if isinstance(r, str) and r]


def save_recent_meetings(paths: list[Path | str]) -> None:
    data = _load_config()
    data["recent_meetings"] = [str(p) for p in paths]
    _save_config(data)


def add_recent_meeting(path: Path | str) -> None:
    path = Path(path)
    paths = [p for p in load_recent_meetings() if p != path]
    paths.insert(0, path)
    save_recent_meetings(paths[:RECENT_MAX])


def remove_recent_meeting(path: Path | str) -> None:
    path = Path(path)
    save_recent_meetings([p for p in load_recent_meetings() if p != path])


def clear_recent_meetings() -> None:
    save_recent_meetings([])


# --- Personal spell-check dictionary ---------------------------------------
# Words the user explicitly marks as correct in the spell-check dialog.
# Stored in config.json so they persist across sessions; on every check
# they're filtered out before the analyzer runs.


def load_personal_dict() -> set[str]:
    raw = _load_config().get("personal_dict", [])
    if not isinstance(raw, list):
        return set()
    return {w for w in raw if isinstance(w, str) and w}


def save_personal_dict(words: set[str]) -> None:
    data = _load_config()
    data["personal_dict"] = sorted(words)
    _save_config(data)


def add_to_personal_dict(word: str) -> None:
    word = (word or "").strip()
    if not word:
        return
    words = load_personal_dict()
    if word in words:
        return
    words.add(word)
    save_personal_dict(words)


def remove_from_personal_dict(word: str) -> None:
    words = load_personal_dict()
    if word in words:
        words.discard(word)
        save_personal_dict(words)


# --- Article templates -----------------------------------------------------
# Reusable per-article presets, each tagged with the committee they belong
# to (captured from meeting.name when saved). Stored in config.json so they
# survive across sessions and are manageable via the "open config in editor"
# button.


_TEMPLATE_FIELDS = ("title", "body", "decision", "legal_refs", "target")


def load_article_templates() -> list[dict]:
    raw = _load_config().get("article_templates", [])
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        name = r.get("name")
        if not isinstance(name, str) or not name:
            continue
        out.append(r)
    return out


def save_article_templates(templates: list[dict]) -> None:
    data = _load_config()
    data["article_templates"] = templates
    _save_config(data)


def add_article_template(
    name: str,
    committee: str = "",
    *,
    title: str = "",
    body: str = "",
    decision: str = "",
    legal_refs: str = "",
    target: str = "",
) -> None:
    """Save an article template, replacing any existing one with the same
    (name, committee) pair."""
    name = (name or "").strip()
    if not name:
        return
    entry = {
        "name": name,
        "committee": committee or "",
        "title": title or "",
        "body": body or "",
        "decision": decision or "",
        "legal_refs": legal_refs or "",
        "target": target or "",
    }
    templates = load_article_templates()
    for i, t in enumerate(templates):
        if t.get("name") == name and t.get("committee", "") == (committee or ""):
            templates[i] = entry
            save_article_templates(templates)
            return
    templates.append(entry)
    save_article_templates(templates)


# --- Known article targets -------------------------------------------------
# Distinct values seen in the "الجهة ذات العلاقة" (target) field, harvested
# every time a meeting is saved. Drives the combobox autocomplete on the
# article target input so the same body names don't have to be retyped.


def load_known_names(key: str) -> list[str]:
    raw = _load_config().get(key, [])
    if not isinstance(raw, list):
        return []
    return sorted({t for t in raw if isinstance(t, str) and t.strip()})


def add_known_names(key: str, names: list[str] | set[str]) -> None:
    cleaned = {(t or "").strip() for t in names}
    cleaned.discard("")
    if not cleaned:
        return
    existing = set(load_known_names(key))
    merged = existing | cleaned
    if merged == existing:
        return
    data = _load_config()
    data[key] = sorted(merged)
    _save_config(data)


def load_known_targets() -> list[str]:
    return load_known_names("known_targets")


def add_known_targets(targets: list[str] | set[str]) -> None:
    add_known_names("known_targets", targets)


def load_signer_name() -> str:
    raw = _load_config().get("signer_name", "")
    return raw.strip() if isinstance(raw, str) else ""


def save_signer_name(name: str) -> None:
    data = _load_config()
    data["signer_name"] = (name or "").strip()
    _save_config(data)


def load_signature_image() -> Path | None:
    """The picture of the signature of the secretary (copied into every meeting folder when it is saved)."""
    raw = _load_config().get("signature_image", "")
    return Path(raw).expanduser() if isinstance(raw, str) and raw.strip() else None


def save_signature_image(path: Path | str | None) -> None:
    data = _load_config()
    data["signature_image"] = str(path) if path else ""
    _save_config(data)


# the names typed in the letters: the offices and colleges they go to, and the co-authors
LETTER_NAMES = ("letter_recipients", "letter_colleges", "letter_coauthors")


def load_update_last_seen() -> str:
    """Tag of the newest release we've already notified about. Empty if
    we've never told the user anything."""
    raw = _load_config().get("update_last_seen_version", "")
    return raw if isinstance(raw, str) else ""


def save_update_last_seen(version: str) -> None:
    data = _load_config()
    data["update_last_seen_version"] = version or ""
    _save_config(data)


def remove_article_template(name: str, committee: str = "") -> None:
    templates = load_article_templates()
    filtered = [
        t for t in templates
        if not (
            t.get("name") == name
            and t.get("committee", "") == (committee or "")
        )
    ]
    if len(filtered) != len(templates):
        save_article_templates(filtered)


# --- Meeting templates -----------------------------------------------------
# Reusable starting points for new meetings: committee name, academic year,
# member roster, approval text, and meeting time — the fields that stay
# constant across the recurring meetings of a council. Stored in config.json
# under "meeting_templates" so they survive across sessions.


def load_meeting_templates() -> list[dict]:
    raw = _load_config().get("meeting_templates", [])
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        name = r.get("name")
        if not isinstance(name, str) or not name:
            continue
        out.append(r)
    return out


def save_meeting_templates(templates: list[dict]) -> None:
    data = _load_config()
    data["meeting_templates"] = templates
    _save_config(data)


def add_meeting_template(
    name: str,
    *,
    committee: str = "",
    academic_year: str = "",
    approval_text: str = "",
    time_digital: str = "",
    members: list[dict] | None = None,
) -> None:
    """Save a meeting template, replacing any existing one with the same name."""
    name = (name or "").strip()
    if not name:
        return
    entry = {
        "name": name,
        "committee": committee or "",
        "academic_year": academic_year or "",
        "approval_text": approval_text or "",
        "time_digital": time_digital or "",
        "members": list(members or []),
    }
    templates = load_meeting_templates()
    for i, t in enumerate(templates):
        if t.get("name") == name:
            templates[i] = entry
            save_meeting_templates(templates)
            return
    templates.append(entry)
    save_meeting_templates(templates)


def remove_meeting_template(name: str) -> None:
    templates = load_meeting_templates()
    filtered = [t for t in templates if t.get("name") != name]
    if len(filtered) != len(templates):
        save_meeting_templates(filtered)


def _read_version() -> str:
    try:
        return importlib.metadata.version(APP_NAME)
    except importlib.metadata.PackageNotFoundError:
        pass
    pyproject = Path(__file__).resolve().parent / "pyproject.toml"
    try:
        with pyproject.open("rb") as f:
            return tomllib.load(f)["project"]["version"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "unknown"


def get_app_info() -> dict:
    return {
        "name": APP_DISPLAY_NAME,
        "version": _read_version(),
        "tagline": APP_TAGLINE,
        "python_version": platform.python_version(),
        "platform": platform.platform(terse=True),
        "config_path": str(CONFIG_FILE),
        "repo_url": APP_REPO_URL,
    }


def main():
    argparse.ArgumentParser(
        description=f"{APP_DISPLAY_NAME} — {APP_TAGLINE}"
    ).parse_args()

    from app import run_app
    run_app()


if __name__ == "__main__":
    main()


def load_welcome_seen() -> bool:
    return _load_config().get("welcome_seen") is True


def save_welcome_seen(seen: bool = True) -> None:
    data = _load_config()
    data["welcome_seen"] = bool(seen)
    _save_config(data)
