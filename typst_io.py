import os
import re
import shutil
from pathlib import Path

from main import (
    load_font,
    load_font_size,
    load_signature_image,
    load_signer_name,
    load_title_font,
    load_title_size,
)
from models import Article, Meeting, Member
from letters_io import SIGNATURE_STEM, SIGNATURE_SUFFIXES, retarget, signature_files

_RESOURCE_ROOT = Path(__file__).resolve().parent
_LIB_TEMPLATE_DIR = _RESOURCE_ROOT / "assets" / "meeting_template" / "lib"


def _copy_writable(src: Path, dst: Path) -> None:
    """Copy a template file, then force owner-write on the destination.

    Templates may live in a read-only location (the Nix store ships files
    at mode 0444). shutil.copy2 propagates that mode, leaving the user with
    files they can't edit. Always add the owner-write bit to anything we
    drop into a user meeting folder.
    """
    shutil.copy2(src, dst)
    dst.chmod(dst.stat().st_mode | 0o200)


def _copytree_writable(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, copy_function=_copy_writable)


def _quote(value: str | None) -> str:
    return (value or "").replace("\\", "\\\\").replace('"', '\\"')


_FILENAME_INVALID_CHARS = '/\\\n\r\t\0:*?"<>|'


def _article_filename(index: int, title: str) -> str:
    words = title.strip().split()[:15]
    slug = " ".join(words)
    slug = "".join(" " if c in _FILENAME_INVALID_CHARS else c for c in slug).strip()
    if not slug:
        slug = "article"
    return f"{index + 1:02d}_{slug}.typ"


def _render_constants(meeting: Meeting) -> str:
    q = _quote
    return (
        '#let accent-color = "#84469D"\n'
        '#let light-accent-color = "#f8f7fa"\n'
        "#let highlight-papers = false\n"
        f'#let body-font = "{q(load_font())}"\n'
        f"#let body-size = {load_font_size()}pt\n"
        f'#let title-font = "{q(load_title_font())}"\n'
        f"#let title-size = {load_title_size()}pt\n"
        "\n"
        f'#let meeting-date = "{q(meeting.date)}"\n'
        f'#let meeting-number = "{q(meeting.number)}"\n'
        f'#let meeting-number-num = "{q(meeting.number_num)}"\n'
        f'#let meeting-time = "{q(meeting.time)}"\n'
        f'#let meeting-time-digital = "{q(meeting.time_digital)}"\n'
        f'#let meeting-name = "{q(meeting.name)}"\n'
        f'#let academic-year = "{q(meeting.academic_year)}"\n'
        f'#let signer-name = "{q(load_signer_name())}"\n'
    )


def _render_article(article: Article) -> str:
    # a cleared field may hold None, which would be written as the word "None"
    target = (article.target or "").strip()
    return (
        '#import "../lib/topics.typ": topic\n'
        '#import "../lib/constants.typ": light-accent-color\n'
        "\n"
        + (f"{article.extra.strip()}\n\n" if (article.extra or "").strip() else "")
        + f"#let title = [\n{article.title or ''}\n]\n"
        "\n"
        f"#let body = [\n{article.body or ''}\n]\n"
        "\n"
        f"#let decision = [\n{article.decision or ''}\n]\n"
        "\n"
        f"#let articles = [\n{article.legal_refs or ''}\n]\n"
        "\n"
        f"#let target = [{target}]\n"
        "\n"
        "#topic(title, body, decision, articles, target)\n"
    )


def _render_main(meeting: Meeting, article_filenames: list[str]) -> str:
    # a cleared field may hold None, which would be written as the word "None"
    def _f(value) -> str:
        return (value or "").strip()

    members_rows = "\n".join(
        f"  [{i + 1}], [{_f(m.name)}], [{_f(m.role)}], [{_f(m.attendance)}], [{_f(m.excuse)}],"
        for i, m in enumerate(meeting.members)
    )
    signatures_rows = "\n".join(
        f"  [{i + 1}], [{_f(m.name)}], []," for i, m in enumerate(meeting.members)
    )
    # a withdrawn topic stays in the list with its include commented out, as one does by hand
    includes = "\n".join(
        ("// " if article.withdrawn else "") + f'#include "articles/{name}"'
        for name, article in zip(article_filenames, meeting.articles)
    )
    return (
        '#import "lib/setup.typ": *\n'
        "\n"
        "#show: setup\n"
        "#meeting-header\n"
        "#table(\n"
        "  columns: (1cm, 2fr, 1fr, 1fr, 1fr),\n"
        "  align: (center, right, center, center, center),\n"
        "  stroke: 0.04em,\n"
        "  fill: (x, y) => if y == 0 { rgb(light-accent-color) },\n"
        "  inset: 1em,\n"
        "  [م], [#align(center)[الاسم]], [الصفة], [حالة الحضور], [سبب التغيب],\n"
        f"{members_rows}\n"
        ")\n"
        "#agenda-section\n"
        "\n"
        f"{includes}\n"
        "\n"
        f"#recommendation([\n{_f(meeting.approval_text)}\n])\n"
        "#table(\n"
        "  columns: (1cm, 1fr, 1fr),\n"
        "  align: (center, right, center),\n"
        "  stroke: 0.04em,\n"
        "  fill: (x, y) => if y == 0 { rgb(light-accent-color) },\n"
        "  inset: 1em,\n"
        "  [م], [#align(center)[الاسم]], [التوقيع],\n"
        f"{signatures_rows}\n"
        ")\n"
        "#closing-notes(\n"
        f"  invitees: [\n{_f(meeting.invitees)}\n],\n"
        f"  notes: [\n{_f(meeting.closing_notes)}\n],\n"
        ")\n"
    )


def _write_text(path: Path, text: str) -> None:
    """Written to a file beside it and then moved over it: a failure leaves the old file, never half of the new."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


# the names the app gives the files of the topics (01_title.typ, and article-01.typ of its older versions):
# only these are removed when a topic goes, so a file put there by hand stays
_OWN_ARTICLE_FILE = re.compile(r"^(\d{2,}_.+|article-\d+)\.typ$")


def _install_signature(lib_dir: Path) -> None:
    """Copies the picture of the signature chosen in the settings to lib/my-signature.<ext> (the letters use it).
    Nothing chosen, or the file is gone: the one already in lib/ stays."""
    source = load_signature_image()
    if source is None or source.suffix.lower() not in SIGNATURE_SUFFIXES or not source.is_file():
        return
    target = lib_dir / f"{SIGNATURE_STEM}{source.suffix.lower()}"
    temporary = target.with_name(target.name + ".tmp")
    shutil.copyfile(source, temporary)
    os.replace(temporary, target)
    target.chmod(target.stat().st_mode | 0o200)
    for other in signature_files(lib_dir.parent):  # one picture only, whatever its format
        if other != target:
            other.unlink(missing_ok=True)


def write_meeting(meeting: Meeting, dest_dir: Path) -> Path:
    """Materialize the meeting as a Typst project at dest_dir.

    Creates dest_dir if missing. Always overwrites generated files
    (main.typ, lib/constants.typ, articles/NN_title.typ) and the .typ files
    of lib/ (setup.typ, topics.typ, letters.typ), so that improvements to
    the template reach saved meetings; other files of lib/ (images) are
    copied the first time only. Every file is written whole or not at all,
    the new ones first; the files of topics that are gone are removed last.

    Returns dest_dir.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    lib_dir = dest_dir / "lib"
    lib_dir.mkdir(exist_ok=True)
    for src in _LIB_TEMPLATE_DIR.iterdir():
        if src.name == "constants.typ":
            continue
        target = lib_dir / src.name
        if src.suffix == ".typ":
            _copy_writable(src, target)
        elif not target.exists():
            if src.is_dir():
                _copytree_writable(src, target)
            else:
                _copy_writable(src, target)
    # Heal pre-existing meetings that were saved before _copy_writable existed:
    # walk the user's lib_dir once and ensure every file is owner-writable.
    for p in lib_dir.rglob("*"):
        if p.is_file():
            p.chmod(p.stat().st_mode | 0o200)
    _install_signature(lib_dir)
    _write_text(lib_dir / "constants.typ", _render_constants(meeting))

    articles_dir = dest_dir / "articles"
    articles_dir.mkdir(exist_ok=True)
    article_filenames = [
        _article_filename(i, art.title) for i, art in enumerate(meeting.articles)
    ]
    for filename, article in zip(article_filenames, meeting.articles):
        _write_text(articles_dir / filename, _render_article(article))

    _write_text(dest_dir / "main.typ", _render_main(meeting, article_filenames))

    # the letters follow a topic whose file got another name (its title changed, or it moved)
    renames = {a.file: name[:-4] for name, a in zip(article_filenames, meeting.articles) if a.file and a.file != name[:-4]}
    if renames:
        retarget(dest_dir, renames)
    for name, article in zip(article_filenames, meeting.articles):
        article.file = name[:-4]

    # the old files go last: if anything above failed, nothing was lost
    keep = set(article_filenames)
    for old in articles_dir.glob("*.typ"):
        if old.name not in keep and _OWN_ARTICLE_FILE.match(old.name):
            old.unlink()

    return dest_dir


def _find_matching_bracket(source: str, start: int) -> int | None:
    """Given index just after an opening [, return index of the matching ].

    Counts only `[` / `]` (with `\\` honored as an escape so `\\[` / `\\]`
    don't affect depth). Bare ASCII `"` is treated as a normal character
    because inside Typst markup it IS one — string delimiters only matter
    in code expressions, which are rare in user-typed field values.
    Tracking them caused real-world parses to fail when content had a
    lone `"` paired with a curly `”`.
    """
    depth = 1
    i = start
    n = len(source)
    while i < n:
        c = source[i]
        if c == "\\" and i + 1 < n:
            i += 2
            continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _unquote(raw: str) -> str:
    return re.sub(r"\\(.)", r"\1", raw)


def _extract_string_let(source: str, name: str) -> str:
    pattern = re.compile(rf'#let\s+{re.escape(name)}\s*=\s*"((?:[^"\\]|\\.)*)"')
    m = pattern.search(source)
    if not m:
        return ""
    return _unquote(m.group(1))


def _extract_content_let(source: str, name: str) -> str:
    pattern = re.compile(rf"#let\s+{re.escape(name)}\s*=\s*\[")
    m = pattern.search(source)
    if not m:
        return ""
    start = m.end()
    end = _find_matching_bracket(source, start)
    if end is None:
        return ""
    return source[start:end].strip()


_STANDARD_LINES = (
    '#import "../lib/topics.typ": topic',
    '#import "../lib/constants.typ": light-accent-color',
    "#topic(title, body, decision, articles, target)",
)


def _extract_extra(text: str) -> str:
    """What an article file holds beyond what the app writes itself (a #let hl, other imports):
    the file without its five fields, its two usual imports and the call of topic."""
    spans = []
    for name in ("title", "body", "decision", "articles", "target"):
        m = re.search(rf"#let\s+{name}\s*=\s*\[", text)
        if m:
            end = _find_matching_bracket(text, m.end())
            if end is not None:
                spans.append((m.start(), end + 1))
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + text[end:]
    lines = [line for line in text.splitlines() if line.strip() not in _STANDARD_LINES]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


_MEMBER_ROW_RE = re.compile(
    r"\[\d+\]\s*,\s*"
    r"\[([^\]]*)\]\s*,\s*"
    r"\[([^\]]*)\]\s*,\s*"
    r"\[([^\]]*)\]\s*,\s*"
    r"\[([^\]]*)\]"
)

# The 5-column header row of the members table. Distinctive enough to
# distinguish it from the 3-column signatures table (which would otherwise
# trip _MEMBER_ROW_RE across pairs of signature rows, producing phantom
# members with names landing in the "excuse" field).
_MEMBERS_HEADER_RE = re.compile(
    r"\[م\]\s*,\s*\[#align\(center\)\[الاسم\]\]\s*,\s*"
    r"\[الصفة\]\s*,\s*\[حالة الحضور\]\s*,\s*\[سبب التغيب\]\s*,"
)


def _extract_members(main_typ: str) -> list[Member]:
    # Anchor on the members table's column-header row rather than on the
    # template macros (#meeting-header / #agenda-section), which old
    # hand-written meetings don't have. Stop at the table-closing `)` on
    # its own line so we never bleed into the signatures table further
    # down the file.
    header = _MEMBERS_HEADER_RE.search(main_typ)
    if header is None:
        return []
    start = header.end()
    close = main_typ.find("\n)", start)
    end = close if close >= 0 else len(main_typ)
    members: list[Member] = []
    for m in _MEMBER_ROW_RE.finditer(main_typ, start, end):
        # Legacy: meetings saved before render-side coercion may have any
        # field baked in as the literal string "None". Treat those as empty
        # so the UI shows a blank field rather than the literal text.
        cleaned = ["" if g.strip() == "None" else g.strip() for g in m.groups()]
        name, role, attendance, excuse = cleaned
        members.append(
            Member(name=name, role=role, attendance=attendance, excuse=excuse)
        )
    return members


def _extract_article_includes(main_typ: str) -> list[tuple[str, bool]]:
    """(file, withdrawn): an include commented out with // is a topic that was withdrawn."""
    found = re.findall(r'^[ \t]*(//[ \t]*)?#include\s+"articles/([^"]+)"', main_typ, re.MULTILINE)
    return [(name, bool(comment)) for comment, name in found]


def _extract_function_content_arg(source: str, fn_name: str) -> str:
    pattern = re.compile(rf"#{re.escape(fn_name)}\s*\(\s*\[")
    m = pattern.search(source)
    if not m:
        return ""
    start = m.end()
    end = _find_matching_bracket(source, start)
    if end is None:
        return ""
    return source[start:end].strip("\n")


def _extract_kwarg_content(source: str, fn_name: str, kwarg: str) -> str:
    fn_match = re.search(rf"#{re.escape(fn_name)}\s*\(", source)
    if not fn_match:
        return ""
    kw_match = re.search(rf"\b{re.escape(kwarg)}\s*:\s*\[", source[fn_match.end() :])
    if not kw_match:
        return ""
    start = fn_match.end() + kw_match.end()
    end = _find_matching_bracket(source, start)
    if end is None:
        return ""
    return source[start:end].strip("\n")


def read_meeting(src_dir: Path) -> Meeting:
    """Parse a Typst meeting project at src_dir into a Meeting dataclass.

    Reads lib/constants.typ for metadata, main.typ for the members table
    and the ordered article #include list, and each articles/*.typ for the
    per-topic #let fields. Tolerant of missing fields (returns empty
    strings/lists for anything not found).
    """
    src_dir = Path(src_dir)
    meeting = Meeting(
        name="", number="", number_num="", date="", time="", academic_year=""
    )

    constants_path = src_dir / "lib" / "constants.typ"
    if constants_path.exists():
        text = constants_path.read_text(encoding="utf-8")
        meeting.name = _extract_string_let(text, "meeting-name")
        meeting.number = _extract_string_let(text, "meeting-number")
        meeting.number_num = _extract_string_let(text, "meeting-number-num")
        meeting.date = _extract_string_let(text, "meeting-date")
        meeting.time = _extract_string_let(text, "meeting-time")
        meeting.time_digital = _extract_string_let(text, "meeting-time-digital")
        meeting.academic_year = _extract_string_let(text, "academic-year")

    main_path = src_dir / "main.typ"
    article_filenames: list[tuple[str, bool]] = []
    if main_path.exists():
        main_text = main_path.read_text(encoding="utf-8")
        meeting.members = _extract_members(main_text)
        article_filenames = _extract_article_includes(main_text)
        approval = _extract_function_content_arg(main_text, "recommendation")
        if approval:
            meeting.approval_text = approval
        invitees = _extract_kwarg_content(main_text, "closing-notes", "invitees")
        if invitees:
            meeting.invitees = invitees
        closing = _extract_kwarg_content(main_text, "closing-notes", "notes")
        if closing:
            # Legacy: meetings saved before the heading moved into the template
            # have "الإضافات والملحوظات:" baked into the notes value. Strip it
            # so the new template doesn't render it twice.
            stripped = re.sub(
                r"^\s*الإضافات\s+والملحوظات\s*:\s*", "", closing
            )
            meeting.closing_notes = stripped

    articles_dir = src_dir / "articles"
    for filename, withdrawn in article_filenames:
        article_path = articles_dir / filename
        if not article_path.exists():
            continue
        text = article_path.read_text(encoding="utf-8")
        # Legacy: meetings saved while the target field could be None had
        # `#let target = [None]` baked in. Strip it on read so the UI shows
        # an empty field rather than the literal "None".
        target = _extract_content_let(text, "target")
        if target == "None":
            target = ""
        meeting.articles.append(
            Article(
                title=_extract_content_let(text, "title"),
                body=_extract_content_let(text, "body"),
                decision=_extract_content_let(text, "decision"),
                legal_refs=_extract_content_let(text, "articles"),
                target=target,
                extra=_extract_extra(text),
                withdrawn=withdrawn,
                file=filename[:-4] if filename.endswith(".typ") else filename,
            )
        )

    return meeting
