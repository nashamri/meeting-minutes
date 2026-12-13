"""What the interface does not draw: Arabic number, date and time phrases, table
placeholders, meeting folders, search, the update check."""

import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date as _date_cls
from pathlib import Path

from main import get_app_info
from models import Meeting
from typst_io import read_meeting
from typst_tables import find_tables


# Marker syntax for collapsed tables in the body textarea: ⟦جدول N⟧.
# The brackets are mathematical white square brackets (U+27E6/27E7) —
# rare enough in typed text that the user is unlikely to produce or
# break them by accident, but they read cleanly in an Arabic context.
# Numbers are 1-indexed by the order tables appear in the body.
_TABLE_PLACEHOLDER_RE = re.compile(r"⟦جدول\s+(\d+)⟧")


def _body_to_display(body: str) -> tuple[str, dict[int, str]]:
    """Hide each #table(...) block behind a ⟦جدول N⟧ marker.

    Returns (display, sources) where display is the body the user
    actually sees in the textarea, and sources[i] is the raw Typst
    source of the i-th table so _display_to_body can substitute it
    back when the user's edits flow into article.body.
    """
    if not body:
        return body, {}
    tables = find_tables(body)
    if not tables:
        return body, {}
    sorted_tables = sorted(tables, key=lambda t: t.raw_start)
    parts: list[str] = []
    sources: dict[int, str] = {}
    pos = 0
    for i, t in enumerate(sorted_tables, start=1):
        parts.append(body[pos : t.raw_start])
        parts.append(f"⟦جدول {i}⟧")
        sources[i] = body[t.raw_start : t.raw_end]
        pos = t.raw_end
    parts.append(body[pos:])
    return "".join(parts), sources


def _display_to_body(display: str, sources: dict[int, str]) -> str:
    """Restore raw Typst sources for every ⟦جدول N⟧ marker in display.

    If a marker's number doesn't appear in `sources` (e.g. the user
    edited the digits, or typed a marker with no backing table) it's
    silently replaced with an empty string — i.e. that table is dropped.
    Deleting a marker is the documented way to delete the underlying
    table from the body.
    """

    def _sub(m: re.Match) -> str:
        return sources.get(int(m.group(1)), "")

    return _TABLE_PLACEHOLDER_RE.sub(_sub, display)


def _meeting_fingerprint(m: Meeting) -> str:
    # fields may hold None: coerce, so the join never trips on it
    parts: list[str] = [
        m.name or "",
        m.number or "",
        m.number_num or "",
        m.date or "",
        m.time or "",
        m.time_digital or "",
        m.academic_year or "",
        m.approval_text or "",
        m.invitees or "",
        m.closing_notes or "",
    ]
    for mem in m.members:
        parts.extend(
            [
                mem.name or "",
                mem.role or "",
                mem.attendance or "",
                mem.excuse or "",
            ]
        )
    for art in m.articles:
        parts.extend(
            [
                art.title or "",
                art.body or "",
                art.decision or "",
                art.legal_refs or "",
                art.target or "",
                "w" if art.withdrawn else "",
            ]
        )
    return hashlib.md5("\x00".join(parts).encode("utf-8")).hexdigest()


def _meeting_label_for_path(p: Path) -> str:
    # Strip the wrapper segment so the label surfaces the meeting identity
    # (council name / year / number) instead of ending in "المحضر".
    parts = list(p.parts)
    if parts and parts[-1] == _MEETING_SUBDIR:
        parts.pop()
    if len(parts) >= 3:
        return " / ".join(parts[-3:])
    return "/".join(parts) if parts else p.name


# Arabic ordinal feminine forms (1-10 stand-alone, plus the ones-shape used
# to build compound numbers 11-99). الجلسة is feminine so this is the form
# that agrees with it. 11-19 take "X عشرة". 21-99 take "X و-tens" where tens
# uses the indefinite-of-the-definite cardinal (العشرون, الثلاثون, ...).
_AR_ORDINAL_FEM_10 = {
    1: "الأولى",
    2: "الثانية",
    3: "الثالثة",
    4: "الرابعة",
    5: "الخامسة",
    6: "السادسة",
    7: "السابعة",
    8: "الثامنة",
    9: "التاسعة",
    10: "العاشرة",
}


_AR_ONES_FEM_FOR_COMPOUND = {
    1: "الحادية",
    2: "الثانية",
    3: "الثالثة",
    4: "الرابعة",
    5: "الخامسة",
    6: "السادسة",
    7: "السابعة",
    8: "الثامنة",
    9: "التاسعة",
}


_AR_TENS = {
    20: "العشرون",
    30: "الثلاثون",
    40: "الأربعون",
    50: "الخمسون",
    60: "الستون",
    70: "السبعون",
    80: "الثمانون",
    90: "التسعون",
}


def _arabic_ordinal_feminine(n: int) -> str:
    if n < 1:
        return ""
    if n <= 10:
        return _AR_ORDINAL_FEM_10[n]
    if 11 <= n <= 19:
        return f"{_AR_ONES_FEM_FOR_COMPOUND[n - 10]} عشرة"
    if 20 <= n <= 99:
        ones = n % 10
        tens = n - ones
        if ones == 0:
            return _AR_TENS[tens]
        return f"{_AR_ONES_FEM_FOR_COMPOUND[ones]} و{_AR_TENS[tens]}"
    # Beyond 99 the word form gets unwieldy; meetings won't realistically
    # hit this. Keep the digit so the document still reads sensibly.
    return f"رقم {n}"


def _sync_number_word(meeting: Meeting) -> None:
    """Derive meeting.number (word form) from meeting.number_num (digit)."""
    s = (meeting.number_num or "").strip()
    if not s:
        meeting.number = ""
        return
    if s.isdigit():
        meeting.number = _arabic_ordinal_feminine(int(s))


# Feminine hours (السَّاعة is feminine), 1-12. _arabic_time_phrase picks the
# right one from a 24h input.
_AR_HOURS_FEM_12 = {
    1: "الواحدة",
    2: "الثانية",
    3: "الثالثة",
    4: "الرابعة",
    5: "الخامسة",
    6: "السادسة",
    7: "السابعة",
    8: "الثامنة",
    9: "التاسعة",
    10: "العاشرة",
    11: "الحادية عشرة",
    12: "الثانية عشرة",
}


def _arabic_period(h: int) -> str:
    if 5 <= h <= 11:
        return "صباحاً"
    if h == 12:
        return "ظهراً"
    if 13 <= h <= 15:
        return "ظهراً"
    if 16 <= h <= 18:
        return "عصراً"
    if 19 <= h <= 23:
        return "مساءً"
    return "ليلاً"  # 0-4


def _arabic_time_phrase(hhmm: str) -> str:
    """Convert HH:MM (24h) into Arabic prose, e.g. '11:00' → 'الحادية عشرة صباحاً'.

    Common quarter-fractions get their idiomatic word form; other minute
    values keep the digit inline so the phrase still reads cleanly.
    """
    parts = (hhmm or "").split(":")
    if len(parts) != 2:
        return ""
    try:
        h, m = int(parts[0]), int(parts[1])
    except ValueError:
        return ""
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return ""
    h12 = h % 12 or 12
    hour_word = _AR_HOURS_FEM_12[h12]
    period = _arabic_period(h)
    if m == 0:
        return f"{hour_word} {period}"
    if m == 15:
        return f"{hour_word} والربع {period}"
    if m == 30:
        return f"{hour_word} والنصف {period}"
    return f"{hour_word} و{m} دقيقة {period}"


_AR_WEEKDAYS_FULL = {
    0: "الإثنين",
    1: "الثلاثاء",
    2: "الأربعاء",
    3: "الخميس",
    4: "الجمعة",
    5: "السبت",
    6: "الأحد",
}


_AR_MONTHS_FULL = {
    1: "يناير",
    2: "فبراير",
    3: "مارس",
    4: "أبريل",
    5: "مايو",
    6: "يونيو",
    7: "يوليو",
    8: "أغسطس",
    9: "سبتمبر",
    10: "أكتوبر",
    11: "نوفمبر",
    12: "ديسمبر",
}


def _arabic_full_date(iso: str) -> str:
    """Convert YYYY-MM-DD (slashes also accepted) into 'الإثنين، 20 مايو 2026'.

    Used to override q-date's abbreviated title (e.g. 'Mon, May 20').
    Returns '' for unparseable input so the caller can use a blank fallback.
    """
    if not iso:
        return ""
    parts = iso.replace("/", "-").split("-")
    if len(parts) != 3:
        return ""
    try:
        y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
        dt = _date_cls(y, m, d)
    except (ValueError, KeyError):
        return ""
    return f"{_AR_WEEKDAYS_FULL[dt.weekday()]}، {d} {_AR_MONTHS_FULL[m]} {y}"


def _sync_time_phrase(meeting: Meeting) -> None:
    """Derive meeting.time (Arabic prose) from meeting.time_digital (HH:MM)."""
    s = (meeting.time_digital or "").strip()
    if not s:
        meeting.time = ""
        return
    phrase = _arabic_time_phrase(s)
    if phrase:
        meeting.time = phrase


_DATE_DISPLAY_RE = re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})")


def _date_from_display(s: str) -> str:
    m = _DATE_DISPLAY_RE.search(s or "")
    if not m:
        return ""
    d, mo, y = m.groups()
    return f"{y}-{int(mo):02d}-{int(d):02d}"


def _date_to_display(iso: str) -> str:
    if not iso:
        return ""
    parts = iso.split("-")
    if len(parts) != 3:
        return ""
    y, mo, d = parts
    return f"{int(d)} / {int(mo)} / {y} م"


_INVALID_PATH_CHARS = "/\\\n\r\t\0"


def _sanitize_path_component(value: str) -> str:
    return "".join("_" if c in _INVALID_PATH_CHARS else c for c in value.strip())


def _normalize_meeting_number(num: str) -> str:
    """Zero-pad a numeric meeting number to at least 2 digits.

    Leaves non-numeric values alone so user input mid-typing isn't mangled.
    """
    stripped = (num or "").strip()
    if stripped.isdigit() and len(stripped) < 2:
        return stripped.zfill(2)
    return stripped


_DIGITS = str.maketrans("\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9", "01234567890123456789")


def _digits_only(text: str, limit: int) -> str:
    """What was typed in a number field: digits only (Arabic-Indic ones become 0-9), `limit` at most."""
    return "".join(c for c in (text or "").translate(_DIGITS) if c in "0123456789")[:limit]


def _is_meeting_dir(src: Path) -> bool:
    """A saved meeting always has a main.typ entry point. read_meeting is
    permissive and returns an empty Meeting if files are missing, so we
    have to check ourselves before calling it."""
    return (src / "main.typ").is_file()


# Legacy folder layout the user often picks at the top level:
#   <academic-year>/<meeting-number>/المحضر/{main.typ,lib/,articles/}
# Allow opening either the wrapper or the inner المحضر folder.
_MEETING_SUBDIR = "المحضر"


def _resolve_meeting_dir(src: Path) -> Path | None:
    """Return the directory that holds main.typ, preferring a `المحضر/`
    subfolder if present. Returns None if neither location has a main.typ.

    Wrapper-first priority matters after a migration: the wrapper is the
    source of truth even if stale top-level files were left behind.
    """
    nested = src / _MEETING_SUBDIR
    if _is_meeting_dir(nested):
        return nested
    if _is_meeting_dir(src):
        return src
    return None


@dataclass
class _SearchHit:
    """One match from the cross-meeting article search."""

    meeting_path: Path
    meeting_label: str
    article_index: int  # 0-based, matches the article-row-N class on disk
    article_title: str
    field_label: str  # which field matched, for the snippet caption
    snippet: str
    # the snippet cut in pieces, (text, is_match): the matches are shown in bold
    pieces: tuple = ()
    withdrawn: bool = False


# Article-level fields the search walks. Order matters: the first matching
# field per article wins so each article shows up as one hit, not five.
_SEARCH_FIELDS: list[tuple[str, str]] = [
    ("title", "العنوان"),
    ("body", "الوصف"),
    ("decision", "القرار"),
    ("legal_refs", "مستند القرار"),
    ("target", "الجهة"),
]


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """_fold_arabic of the text, and for each character of the result where it was in the text."""
    table = str.maketrans("أإآىة", "ااايه")
    folded: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text or ""):
        if _TASHKEEL_RE.match(char):
            continue
        folded.append(char.lower().translate(table) if len(char.lower()) == 1 else char)
        origin.append(index)
    return "".join(folded), origin


def _find_words(text: str, words: list[str]) -> list[tuple[int, int]]:
    """Where the words are in the text (start, end of the original), in order, without overlaps."""
    folded, origin = _fold_with_map(text)
    spans = []
    for word in words:
        start = folded.find(word)
        while start >= 0:
            spans.append((origin[start], origin[start + len(word) - 1] + 1))
            start = folded.find(word, start + len(word))
    spans.sort()
    merged: list[tuple[int, int]] = []
    for begin, end in spans:
        if merged and begin <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((begin, end))
    return merged


def _make_pieces(text: str, words: list[str], width: int = 70) -> tuple[tuple[str, bool], ...]:
    """A window of the text around the first match, as pieces (text, is_match); newlines are spaces."""
    flat = (text or "").replace("\n", " ")
    spans = _find_words(flat, words)
    if not spans:
        return ((flat[:width] + ("…" if len(flat) > width else ""), False),)
    first_start, first_end = spans[0]
    half = max(0, (width - (first_end - first_start)) // 2)
    start = max(0, first_start - half)
    end = min(len(flat), first_end + half)
    pieces: list[tuple[str, bool]] = []
    if start > 0:
        pieces.append(("…", False))
    at = start
    for begin, stop in spans:
        if stop <= start or begin >= end:
            continue
        begin, stop = max(begin, start), min(stop, end)
        if begin > at:
            pieces.append((flat[at:begin], False))
        pieces.append((flat[begin:stop], True))
        at = stop
    if at < end:
        pieces.append((flat[at:end], False))
    if end < len(flat):
        pieces.append(("…", False))
    return tuple(pieces)


def _make_snippet(text: str, query: str, width: int = 80) -> str:
    """The window of the text around the first match, as one line."""
    return "".join(piece for piece, _match in _make_pieces(text, _fold_arabic(query).split(), width))


def _meeting_sort_key(label: str) -> tuple:
    """Committee by name, then the newest year and session first."""
    parts = [p.strip() for p in label.split(" / ")]
    def number(text: str) -> int:
        found = re.findall(r"\d+", text or "")
        return int(found[0]) if found else 0
    committee = parts[0] if parts else ""
    year = number(parts[1]) if len(parts) > 1 else 0
    session = number(parts[2]) if len(parts) > 2 else 0
    return (committee, -year, -session, label)


def _hit_for(article, index: int, words: list[str], meeting_path: Path, label: str) -> _SearchHit | None:
    """A hit when every word is somewhere in the topic; the field shown is the first that has one."""
    texts = {attr: getattr(article, attr, "") or "" for attr, _ in _SEARCH_FIELDS}
    folded = _fold_arabic(" ".join(texts.values()))
    if not words or not all(word in folded for word in words):
        return None
    # the title is shown whole above: the snippet is from another field when one has a word
    order = [f for f in _SEARCH_FIELDS if f[0] != "title"] + [f for f in _SEARCH_FIELDS if f[0] == "title"]
    for attr, field_label in order:
        if _find_words(texts[attr], words):
            return _SearchHit(
                meeting_path=meeting_path, meeting_label=label, article_index=index,
                article_title=(article.title or f"موضوع {index + 1}").strip(), field_label=field_label,
                snippet=_make_snippet(texts[attr], " ".join(words)), pieces=_make_pieces(texts[attr], words),
                withdrawn=bool(getattr(article, "withdrawn", False)),
            )
    return None


def _search_articles(root: Path, query: str) -> list[_SearchHit]:
    """Walks the meetings under root and finds the topics that have every word of the query
    (diacritics and the forms of alef, ya and ta marbuta do not matter) in their title, text,
    decision, references or target. main.typ is not searched, so the names of members and
    committees do not fill the results. Each topic is one hit, with the first field that has a
    word; the hits are by committee, newest meeting first, and the topics in their order."""
    words = _fold_arabic(query or "").split()
    if not words or not root.exists() or not root.is_dir():
        return []
    hits: list[_SearchHit] = []
    # rglob("main.typ") finds every meeting dir under the root, however the folders nest
    for main_path in root.rglob("main.typ"):
        meeting_dir = main_path.parent
        try:
            meeting = read_meeting(meeting_dir)
        except Exception:
            continue
        label = _meeting_label_for_path(meeting_dir)
        for index, article in enumerate(meeting.articles):
            hit = _hit_for(article, index, words, meeting_dir, label)
            if hit:
                hits.append(hit)
    hits.sort(key=lambda h: (_meeting_sort_key(h.meeting_label), str(h.meeting_path), h.article_index))
    return hits


def _subprocess_kwargs() -> dict:
    """Extra subprocess kwargs to suppress the transient console window
    Windows pops for each child process. No-op on macOS/Linux.

    Without CREATE_NO_WINDOW, every typst call from a windowed pywebview
    parent flashes a console — bad UX during compile/print since multiple
    typst invocations happen back-to-back.
    """
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _parse_version(s: str) -> tuple:
    """Lenient version parser: '1.2.3', 'v1.2.3', '1.2.3-rc1' all work.

    Each dotted segment yields its leading-digit run (so '3-rc1' → 3).
    Missing segments are treated as 0. The returned tuple is suitable
    for direct comparison.
    """
    s = (s or "").lstrip("vV").strip()
    parts: list[int] = []
    for chunk in s.split("."):
        digits = ""
        for c in chunk:
            if c.isdigit():
                digits += c
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _fetch_latest_release_blocking() -> dict | None:
    """Fetch the latest GitHub release for the app's repo. Returns the
    parsed JSON dict, or None on any failure (network, rate limit, etc.).
    Runs synchronously — call via asyncio.to_thread.

    Uses certifi's CA bundle explicitly because Nix-built Pythons
    don't pick up the system bundle, which makes the default ssl context
    reject every HTTPS cert.
    Falls back to the default context if certifi isn't installed.
    """
    import json
    import re
    import ssl
    import urllib.request

    repo_url = get_app_info().get("repo_url", "")
    m = re.search(r"github\.com/([^/]+)/([^/]+)", repo_url)
    if not m:
        return None
    api = f"https://api.github.com/repos/{m.group(1)}/{m.group(2)}/releases/latest"
    try:
        import certifi

        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ctx = ssl.create_default_context()
    try:
        req = urllib.request.Request(
            api, headers={"User-Agent": "meeting-minutes-update-check"}
        )
        with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


# --- typing a time ----------------------------------------------------------------

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MARKS = dict.fromkeys(("ص", "صباحا", "صباحاً", "am", "a"), "am")
_MARKS.update(dict.fromkeys(("م", "مساء", "مساءً", "عصرا", "عصراً", "pm", "p"), "pm"))
_MARKS.update(dict.fromkeys(("ظهرا", "ظهراً"), "noon"))
_MARKS.update(dict.fromkeys(("ليلا", "ليلاً"), "night"))
_TIME_RE = re.compile(r"^(\d{1,2})(?:[:.٫،,](\d{2}))?(?!\d)\s*(.*)$")
_TIME_COMPACT_RE = re.compile(r"^(\d{3,4})(?!\d)\s*(.*)$")
_DIACRITICS_RE = re.compile("[ً-ْـ]")


def _parse_time_text(text: str) -> str | None:
    """What a person types for a time → 'HH:MM' (24h), or None when it is not a time.

    Accepts 13:30, 1:30 م, 1.30pm, 130م, ١٣٣٠, 9 ص, 9 صباحاً, 12 ظهراً ...
    Without ص or م, an hour from 1 to 6 is taken as the afternoon and 7 to 11 as the
    morning (meetings are in working hours); 13 to 23 and 0 are read as 24-hour.
    """
    s = _DIACRITICS_RE.sub("", (text or "").translate(_ARABIC_DIGITS)).strip().lower()
    match = _TIME_COMPACT_RE.match(s)
    if match:
        number, rest = int(match.group(1)), match.group(2)
        hour, minute = number // 100, number % 100
    else:
        match = _TIME_RE.match(s)
        if not match:
            return None
        hour, minute, rest = int(match.group(1)), int(match.group(2) or 0), match.group(3)
    rest = rest.replace(".", "").replace(" ", "")
    mark = _MARKS.get(rest) if rest else None
    if rest and mark is None:
        return None
    if not (0 <= minute <= 59) or not (0 <= hour <= 23):
        return None
    if hour > 12 or hour == 0:
        if mark == "am" and hour > 12:
            return None
        if mark in ("pm", "noon", "night") and hour == 0:
            return None
        return f"{hour:02d}:{minute:02d}"
    if mark == "am":
        hour = 0 if hour == 12 else hour
    elif mark in ("pm", "noon"):
        hour = hour if hour == 12 else hour + 12
    elif mark == "night":
        hour = 0 if hour == 12 else hour + 12 if hour >= 6 else hour
    elif mark is None:
        if 1 <= hour <= 6:
            hour += 12
    return f"{hour:02d}:{minute:02d}"


def _time_display(hhmm: str) -> str:
    """'13:30' → '1:30 م'."""
    parts = (hhmm or "").split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return hhmm or ""
    hour, minute = int(parts[0]), int(parts[1])
    return f"{hour % 12 or 12}:{minute:02d} {'ص' if hour < 12 else 'م'}"


def _time_choices() -> list[str]:
    """The times offered in the list: every half hour from 7:00 ص to 9:00 م."""
    return [_time_display(f"{h:02d}:{m:02d}") for h in range(7, 22) for m in (0, 30) if (h, m) != (21, 30)]


_TASHKEEL_RE = re.compile("[ً-ْـ]")


def _fold_arabic(text: str) -> str:
    """For finding: no case, no diacritics, one kind of alef, ya and ta marbuta."""
    text = _TASHKEEL_RE.sub("", text or "").lower()
    return text.translate(str.maketrans("أإآىة", "ااايه"))


def _article_matches(article, query: str) -> bool:
    """Every word of the query is somewhere in the topic (title, text, decision, references or target)."""
    words = _fold_arabic(query).split()
    if not words:
        return True
    haystack = _fold_arabic(" ".join(getattr(article, attr, "") or "" for attr, _ in _SEARCH_FIELDS))
    return all(word in haystack for word in words)
