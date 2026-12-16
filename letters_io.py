"""The letters of a meeting: the small Typst files of its `letters/` folder, one per letter.

A letter file imports the decision of one topic and calls one function of `lib/letters.typ`. The files are
written and read here; the folder is kept as it is (the letters of older meetings, written by hand or by the
`letters` tool, are read as well, and a file that is not a letter of this kind is left alone).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

LETTERS_DIR = "letters"
SIGNATURE_STEM = "my-signature"  # lib/my-signature.png (or .jpg, .svg...): the signature of the secretary, from the settings
SIGNATURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp")

# kind -> (name shown, function of lib/letters.typ, the word the file name starts with)
HR, COLLEGE, UNI = "hr", "college", "uni"
KINDS = {
    HR: ("تبليغ للموارد البشرية", "hr-letter", "تبليغ"),
    COLLEGE: ("تبليغ لكلية", "college-letter", "تبليغ"),
    UNI: ("مذكرة لمجلس الجامعة", "uni-letter", "مذكرة"),
}
DEFAULT_RECIPIENT = "المشرف على الإدارة العامة للموارد البشرية"  # the one of lib/letters.typ's hr-letter


@dataclass
class Letter:
    kind: str
    article: str  # the file of the topic, without .typ (01_title)
    number: int = 0  # the number of the topic in the minutes (the decision number begins with it)
    recipient: str = ""  # the office (hr) or the college
    co_author: str = ""
    file: Path | None = None


@dataclass
class Topic:
    stem: str
    number: int  # in the minutes: the withdrawn topics are not counted


_INCLUDE = re.compile(r'^#include "articles/(.+)\.typ"', re.MULTILINE)


def topics(meeting_dir: Path) -> list[Topic]:
    """The topics that are in the minutes, in the order of main.typ (a commented-out include is a withdrawn topic)."""
    main = Path(meeting_dir) / "main.typ"
    if not main.is_file():
        return []
    text = main.read_text(encoding="utf-8")
    return [Topic(m.group(1), index + 1) for index, m in enumerate(_INCLUDE.finditer(text))]


def _q(value: str) -> str:
    return (value or "").replace("\\", "\\\\").replace('"', '\\"')


def render(letter: Letter, signature_name: str | None) -> str:
    """The text of the letter's file. signature_name: the file of the signature in lib/, or None when there is none."""
    function = KINDS[letter.kind][1]
    signature = f'"/lib/{signature_name}"' if signature_name else "none"
    head = f'#import "../lib/letters.typ": {function}\n'
    if letter.kind == UNI:
        return (
            head
            + '#import "../lib/constants.typ": meeting-date, meeting-number\n'
            + f'#import "../articles/{letter.article}.typ": title, body, decision, articles\n\n'
            + f"#uni-letter(title, body, decision, meeting-number, meeting-date, articles)\n"
        )
    call = "meeting-number, meeting-date, decision, decision-number"
    if letter.kind == COLLEGE:
        call += f', "{_q(letter.recipient)}"'
    else:
        call += f', recipient: "{_q(letter.recipient or DEFAULT_RECIPIENT)}"'
    call += f', co-author: "{_q(letter.co_author)}", signature: {signature}'
    return (
        head
        + '#import "../lib/constants.typ": meeting-date, meeting-number, meeting-number-num, academic-year\n'
        + f'#import "../articles/{letter.article}.typ": decision\n\n'
        + f"#let decision-number = [{letter.number}/  #meeting-number-num / #academic-year]\n\n"
        + f"#{function}({call})\n"
    )


_FUNCTIONS = {function: kind for kind, (_n, function, _w) in KINDS.items()}
_IMPORT = re.compile(r'#import "\.\./articles/(.+?)\.typ"')
_CALL = re.compile(r"^#(hr-letter|college-letter|uni-letter)\(", re.MULTILINE)
_NUMBER = re.compile(r"#let decision-number = \[\s*(\d+)")
_STRING = r'"((?:[^"\\]|\\.)*)"'


def _unquote(raw: str) -> str:
    return re.sub(r"\\(.)", r"\1", raw)


def parse(text: str) -> Letter | None:
    """The letter a file describes, or None if it is not a call of one of the three letter functions."""
    call = _CALL.search(text)
    article = _IMPORT.search(text)
    if call is None or article is None:
        return None
    kind = _FUNCTIONS[call.group(1)]
    arguments = text[call.end():]
    letter = Letter(kind, article.group(1))
    number = _NUMBER.search(text)
    letter.number = int(number.group(1)) if number else 0
    co_author = re.search(rf"co-author:\s*{_STRING}", arguments)
    letter.co_author = _unquote(co_author.group(1)) if co_author else ""
    if kind == COLLEGE:
        # the college is the fifth argument, after the four names
        college = re.search(rf"decision-number,\s*{_STRING}", arguments)
        letter.recipient = _unquote(college.group(1)) if college else ""
    elif kind == HR:
        recipient = re.search(rf"recipient:\s*{_STRING}", arguments)
        letter.recipient = _unquote(recipient.group(1)) if recipient else DEFAULT_RECIPIENT
    return letter


def read_letters(meeting_dir: Path) -> list[Letter]:
    folder = Path(meeting_dir) / LETTERS_DIR
    found = []
    for path in sorted(folder.glob("*.typ")) if folder.is_dir() else []:
        try:
            letter = parse(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if letter is not None:
            letter.file = path
            found.append(letter)
    return found


def _write_text(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


_BAD = '/\\\n\r\t\0:*?"<>|'


NAME_SCHEME = re.compile(r"^\d+_(?:تبليغ|مذكرة)_")  # the letters the app names itself: only these are renamed by it


def _part(text: str, words: int) -> str:
    text = "".join(" " if c in _BAD or c == "_" else c for c in text or "")
    return " ".join(text.split()[:words])


MAX_NAME = 100  # characters of a file's name without .typ: Arabic takes two bytes a letter, a name may have 255 bytes
MAX_TARGET = 45  # of them for the recipient
MAX_BYTES = 200  # of UTF-8, to leave room for ".pdf" and " (2)"


def _clip(text: str, limit: int) -> str:
    """The text cut to at most `limit` characters (and MAX_BYTES bytes), at the end of a word when one is near."""
    text = text.strip()
    cut = text[: max(limit, 0)]
    while len(cut.encode("utf-8")) > MAX_BYTES:
        cut = cut[:-1]
    if len(cut) == len(text):
        return text
    space = cut.rfind(" ")
    if text[len(cut)] != " " and space > len(cut) // 2:
        cut = cut[:space]
    return cut.rstrip(" _")


def scheme_name(letter: Letter, number: int | None = None) -> str:
    """<number of the topic>_تبليغ_<recipient>_<title of the topic>.typ (a memo: <number>_مذكرة_<title>.typ).
    A long recipient or title is cut, so that the name (and the one of the PDF) stays a reasonable length."""
    number = letter.number if number is None else number
    title = re.sub(r"^\d+_", "", letter.article)
    target = _clip(_part(letter.recipient, 6), MAX_TARGET) if letter.kind != UNI else ""
    head = "_".join(p for p in [f"{number:02d}", KINDS[letter.kind][2], target] if p)
    name = "_".join(p for p in [head, _clip(_part(title, 15), MAX_NAME - len(head) - 1)] if p)
    return _clip(name, MAX_NAME) + ".typ"


def _free(folder: Path, name: str, own: Path | None = None) -> Path:
    path, stem, count = folder / name, name[:-4], 1
    while path.exists() and path != own:
        count += 1
        path = folder / f"{stem} ({count}).typ"
    return path


def new_file_name(meeting_dir: Path, letter: Letter) -> Path:
    """A file name nobody has: the scheme's, then the same with (2)."""
    return _free(Path(meeting_dir) / LETTERS_DIR, scheme_name(letter))


def sync_name(letter: Letter, number: int) -> None:
    """A letter named by the scheme follows its recipient, its topic's title and its number: the file (and its PDF) is renamed.
    A file named any other way (an older letter) keeps its name."""
    if letter.file is None or not NAME_SCHEME.match(letter.file.name):
        return
    wanted = scheme_name(letter, number)
    if wanted == letter.file.name or re.fullmatch(re.escape(wanted[:-4]) + r"( \(\d+\))?\.typ", letter.file.name):
        return
    target = _free(letter.file.parent, wanted, letter.file)
    pdf = letter.file.with_suffix(".pdf")
    os.replace(letter.file, target)
    if pdf.is_file():
        os.replace(pdf, target.with_suffix(".pdf"))
    letter.file = target


def signature_files(meeting_dir: Path) -> list[Path]:
    """The picture of the signature in lib/ of the meeting (at most one: the settings' picture replaces it)."""
    lib = Path(meeting_dir) / "lib"
    return [lib / f"{SIGNATURE_STEM}{s}" for s in SIGNATURE_SUFFIXES if (lib / f"{SIGNATURE_STEM}{s}").is_file()]


def write_letter(meeting_dir: Path, letter: Letter) -> Path:
    """Writes the letter's file (a new letter gets a new name); the letter's .file is set."""
    meeting_dir = Path(meeting_dir)
    (meeting_dir / LETTERS_DIR).mkdir(exist_ok=True)
    if letter.file is None:
        letter.file = new_file_name(meeting_dir, letter)
    pictures = signature_files(meeting_dir)
    _write_text(letter.file, render(letter, pictures[0].name if pictures else None))
    return letter.file


def remove_letter(letter: Letter) -> None:
    """Removes the letter's file and the PDF made from it."""
    if letter.file is not None:
        letter.file.unlink(missing_ok=True)
        letter.file.with_suffix(".pdf").unlink(missing_ok=True)


def pdf_state(letter: Letter, meeting_dir: Path) -> str:
    """"none": no PDF yet; "old": the PDF is older than the letter or than the topic it quotes; "done"."""
    if letter.file is None:
        return "none"
    pdf = letter.file.with_suffix(".pdf")
    if not pdf.is_file():
        return "none"
    stamp = pdf.stat().st_mtime
    sources = [letter.file, Path(meeting_dir) / "articles" / f"{letter.article}.typ", Path(meeting_dir) / "lib" / "constants.typ"]
    return "old" if any(s.is_file() and s.stat().st_mtime > stamp for s in sources) else "done"


def renumber(letter: Letter, number: int) -> None:
    """Changes only the number of the decision in the letter's file (the rest of it may have been edited by hand)."""
    if letter.file is None or letter.kind == UNI:
        return
    text = letter.file.read_text(encoding="utf-8")
    new = _NUMBER.sub(lambda m: m.group(0).replace(m.group(1), str(number), 1), text, count=1)
    if new != text:
        _write_text(letter.file, new)
    letter.number = number


def retarget(meeting_dir: Path, renames: dict[str, str]) -> None:
    """The letters that quote a topic whose file was renamed (old stem -> new stem) quote the new file."""
    folder = Path(meeting_dir) / LETTERS_DIR
    pattern = re.compile(r'(#import "\.\./articles/)(.+?)(\.typ")')
    for path in sorted(folder.glob("*.typ")) if folder.is_dir() else []:
        try:
            text = path.read_text(encoding="utf-8")
            new = pattern.sub(lambda m: m.group(1) + renames.get(m.group(2), m.group(2)) + m.group(3), text)
            if new != text:
                _write_text(path, new)
        except (OSError, UnicodeDecodeError):
            continue
