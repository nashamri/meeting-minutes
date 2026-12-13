"""The tab of the letters: for each topic of the minutes, the letters sent after the meeting (notices to an office
or a college, a memo to the university council), written to the `letters/` folder of the meeting and made into PDFs."""

from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path

import raven as r

import letters_io as L
import logic
import rvui as ui
from main import LETTER_NAMES, add_known_names, load_known_names
from tabs import LETTERS
from typst_runner import find_typst, typst_font_dir

RECIPIENTS, COLLEGES, COAUTHORS = LETTER_NAMES


def _topic_name(stem: str) -> str:
    return re.sub(r"^\d+_", "", stem)  # 01_title -> title


def _suggestions(key: str, letters, attribute: str, first=()) -> list[str]:
    names = {*first, *load_known_names(key), *(getattr(x, attribute) for x in letters)}
    names.discard("")
    return sorted(names)


def build_letters(app) -> None:
    page = app.page_boxes[LETTERS]
    ui.clear(page)
    folder = app.loaded_path
    make = ui.button("إنشاء ملفات PDF", lambda: make_pdfs(app), icon_name="download", name="letters-make",
                     tooltip="يحفظ الاجتماع ثم يصدّر كل الخطابات")
    ui.add(page, ui.hbox(app.title("الخطابات"), ui.spacer(), make))
    if folder is None or not folder.is_dir():
        ui.add(page, app.muted("احفظ الاجتماع أولاً: الخطابات تُكتب في مجلد الاجتماع، وتقتبس قرارات مواضيعه."))
        ui.add(page, ui.button("حفظ", app.save, icon_name="save", name="letters-save", halign=r.R_HALIGN_LEFT))
        return
    if app.is_dirty():
        ui.add(page, app.muted("في الاجتماع تغييرات غير محفوظة: تظهر في الخطابات بعد الحفظ، ويُحفظ الاجتماع قبل التصدير."))

    topics = L.topics(folder)
    letters = L.read_letters(folder)
    shown = {t.stem for t in topics}
    if not topics:
        ui.add(page, app.muted("لا توجد مواضيع في المحضر."))
    for topic in topics:
        mine = [x for x in letters if x.article == topic.stem]
        ui.add(page, _topic_card(app, folder, topic, mine, letters))
    orphans = [x for x in letters if x.article not in shown]
    if orphans:
        ui.add(page, app.title("خطابات موضوعها ليس في المحضر"))
        ui.add(page, app.muted("موضوعها مسحوب أو محذوف. يمكن حذفها من هنا."))
        for letter in orphans:
            ui.add(page, _letter_row(app, folder, letter, None, letters))


_KIND, _NOTE, _ICON = 130, 92, 34  # the widths of the first column, of the state of the PDF, and of an icon button: the header above the rows uses them


def _columns_header(app) -> int:
    """The names of the columns of the letters of a topic (the fields have no label of their own)."""
    heading = lambda text, tip, fill: ui.label(text, size=13, role=r.R_COLOR_TEXT_PLACEHOLDER, fill=fill, tooltip=tip)
    return ui.hbox(
        ui.label("", width=_KIND),
        heading("المرسل إليه", "الجهة التي يُوجَّه إليها الخطاب: «سعادة …». للكلية: اسم الكلية فقط.", 3),
        heading("المُعِدّ", "اسم من أعدّ الخطاب: يُكتب بخط صغير في زاوية الخطاب. اختياري.", 2),
        ui.label("", width=_NOTE + 2 * _ICON + 12),
        spacing=6,
    )


def _topic_card(app, folder: Path, topic: L.Topic, mine, letters) -> int:
    tint = ui.color(r.R_COLOR_ACCENT)
    badge = ui.border(ui.label(str(topic.number), bold=True, bold_font=app.bold, role=r.R_COLOR_ACCENT, halign=r.R_HALIGN_CENTER),
                      padding=(8, 2, 8, 2), radius=7, background=(*tint[:3], 0.16), valign=r.R_VALIGN_CENTER, width=34)
    adds = [
        ui.button(f"+ {L.KINDS[kind][0]}", lambda k=kind: add_letter(app, folder, topic, k), style="flat",
                  name=f"letter-add-{kind}-{topic.number}")
        for kind in (L.HR, L.COLLEGE, L.UNI)
        if not any(x.kind == kind for x in mine)  # one letter of each kind for a topic: the button goes once it is there
    ]
    rows = [_letter_row(app, folder, x, topic, letters) for x in mine]
    header = [_columns_header(app)] if any(x.kind != L.UNI for x in mine) else []
    return ui.border(
        ui.vbox(
            ui.hbox(badge, ui.label(_topic_name(topic.stem), bold=True, bold_font=app.bold, fill=1), spacing=10),
            *header,
            *rows,
            ui.hbox(*adds, spacing=4) if adds else None,
            spacing=8,
        ),
        padding=10, outline=ui.color(r.R_COLOR_SEPARATOR),
    )


def _letter_row(app, folder: Path, letter: L.Letter, topic: L.Topic | None, letters) -> int:
    name = letter.file.stem if letter.file else ""

    def save():
        try:
            L.write_letter(folder, letter)
        except OSError as exc:
            app.notify(f"تعذّر كتابة الخطاب: {exc}", "negative")

    def set_recipient(text):
        letter.recipient = text
        save()

    def set_co_author(text):
        letter.co_author = text
        save()

    fields = []
    if letter.kind == L.HR:
        options = _suggestions(RECIPIENTS, letters, "recipient", first=(L.DEFAULT_RECIPIENT,))
        fields.append(ui.combo(options, letter.recipient, set_recipient, editable=True, fill=3, name=f"recipient-{name}"))
    elif letter.kind == L.COLLEGE:
        options = _suggestions(COLLEGES, [x for x in letters if x.kind == L.COLLEGE], "recipient")
        fields.append(ui.combo(options, letter.recipient, set_recipient, editable=True, fill=3, name=f"college-{name}"))
    if letter.kind != L.UNI:
        options = _suggestions(COAUTHORS, letters, "co_author")
        fields.append(ui.combo(options, letter.co_author, set_co_author, editable=True, fill=2, name=f"coauthor-{name}"))
    if not fields:
        fields.append(ui.spacer())

    state = L.pdf_state(letter, folder)
    if topic is not None and letter.kind != L.UNI and letter.number != topic.number:
        note = ui.label("الرقم سيتغيّر", size=13, role=r.R_COLOR_WARNING, width=_NOTE, tooltip="رقم الموضوع في المحضر تغيّر: يُحدَّث عند التصدير")
    else:
        text, role = {"none": ("", None), "old": ("PDF قديم", r.R_COLOR_WARNING), "done": ("PDF جاهز", r.R_COLOR_SUCCESS)}[state]
        note = ui.label(text, size=13, role=role, width=_NOTE)
    if state != "none":
        opener = ui.button("", lambda: app.open_external(letter.file.with_suffix(".pdf")), icon_name="external-link", style="flat",
                           tooltip="فتح PDF", width=_ICON)
    else:
        opener = ui.label("", width=_ICON)  # the room of the button (a spacer would give none: it has no width of its own), so the fields keep their columns
    remove = ui.button("", lambda: remove_letter(app, letter), icon_name="delete", style="flat", tooltip="حذف الخطاب", width=_ICON, name=f"letter-del-{name}")
    kind = ui.label(L.KINDS[letter.kind][0], width=130, bold=True, bold_font=app.bold)
    return ui.hbox(kind, *fields, note, opener, remove, spacing=6)


def add_letter(app, folder: Path, topic: L.Topic, kind: str) -> None:
    if any(x.kind == kind and x.article == topic.stem for x in L.read_letters(folder)):
        return
    letter = L.Letter(kind, topic.stem, topic.number, L.DEFAULT_RECIPIENT if kind == L.HR else "")
    try:
        L.write_letter(folder, letter)
    except OSError as exc:
        app.notify(f"تعذّر كتابة الخطاب: {exc}", "negative")
        return
    build_letters(app)


def remove_letter(app, letter: L.Letter) -> None:
    def do():
        L.remove_letter(letter)
        build_letters(app)

    app.confirm("حذف الخطاب", f"سيُحذف ملف الخطاب وملف PDF الخاص به:\n{letter.file.name if letter.file else ''}", "حذف", do)


def make_pdfs(app) -> None:
    """Saves the meeting, brings the numbers of the letters up to date, and makes a PDF of each."""
    app.save(then=lambda folder: _start(app, folder))


def _start(app, folder: Path) -> None:
    typst = find_typst()
    if typst is None:
        app.notify("لم يتم العثور على برنامج typst. الرجاء تثبيته.", "negative")
        return
    if app.compiling_letters:
        return
    numbers = {t.stem: t.number for t in L.topics(folder)}
    letters = L.read_letters(folder)
    for letter in letters:
        if letter.article in numbers and letter.number != numbers[letter.article]:
            L.renumber(letter, numbers[letter.article])
        if letter.article in numbers:
            L.sync_name(letter, numbers[letter.article])
    if not letters:
        app.notify("لا توجد خطابات. أضف خطاباً من أحد المواضيع.", "warning")
        build_letters(app)
        return
    for key, attribute, kinds in ((RECIPIENTS, "recipient", (L.HR,)), (COLLEGES, "recipient", (L.COLLEGE,)), (COAUTHORS, "co_author", None)):
        add_known_names(key, [getattr(x, attribute) for x in letters if kinds is None or x.kind in kinds])
    app.compiling_letters = True
    app.notify(f"جارٍ تصدير {len(letters)} خطاباً...", "info", 3)
    fonts = typst_font_dir()
    font_args = ["--font-path", str(fonts), "--ignore-system-fonts"] if fonts else []

    def work():
        failed = []
        for letter in letters:
            try:
                result = subprocess.run(
                    [str(typst), "compile", *font_args, "--root", str(folder), str(letter.file), str(letter.file.with_suffix(".pdf"))],
                    capture_output=True, encoding="utf-8", errors="replace", timeout=60, **logic._subprocess_kwargs())
                if result.returncode != 0:
                    failed.append((letter.file.name, (result.stderr or result.stdout).strip()[:300] or "خطأ غير معروف"))
            except (OSError, subprocess.TimeoutExpired) as exc:
                failed.append((letter.file.name, str(exc)))
        ui.post(lambda: done(failed, len(letters)))

    def done(failed, total):
        app.compiling_letters = False
        if app.loaded_path == folder:
            build_letters(app)
        if failed:
            name, error = failed[0]
            app.notify(f"فشل تصدير {len(failed)} من {total}. {name}: {error}", "negative", 10)
        else:
            app.notify(f"تم تصدير {total} خطاباً", "positive", 5)

    threading.Thread(target=work, daemon=True).start()
