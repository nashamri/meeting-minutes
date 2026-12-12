"""The meeting minutes interface, drawn by Raven."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import raven as r

import logic
import rvui as ui
import recovery
import underline
from main import (
    APP_DISPLAY_NAME,
    DEFAULT_FONT_SIZE,
    DEFAULT_TITLE_SIZE,
    FONT_LABELS,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    _load_config,
    _save_config,
    add_article_template,
    add_known_targets,
    add_meeting_template,
    add_recent_meeting,
    add_to_personal_dict,
    clear_recent_meetings,
    get_app_info,
    load_article_templates,
    load_font,
    load_font_size,
    load_known_targets,
    load_meeting_templates,
    load_meetings_root,
    load_personal_dict,
    load_recent_meetings,
    load_theme,
    load_look,
    load_ui_font,
    save_ui_font,
    UI_FONTS,
    load_title_font,
    load_title_size,
    load_update_last_seen,
    remove_article_template,
    remove_meeting_template,
    remove_recent_meeting,
    save_font,
    save_font_size,
    save_meetings_root,
    save_theme,
    save_look,
    save_title_font,
    save_title_size,
    save_update_last_seen,
)
from models import ATTENDANCE_OPTIONS, Article, Meeting, Member
from typst_io import read_meeting, write_meeting
from typst_runner import find_typst, typst_font_dir
from typst_tables import (
    add_column,
    add_row,
    append_table_to_body,
    cell_from_readable,
    cell_readable,
    find_tables,
    new_table,
    remove_column,
    remove_row,
    replace_table_in_body,
    serialize_table,
)

TABS = [("معلومات الاجتماع", "calendar"), ("المواضيع", "file"), ("الاعتماد", "check-circle"), ("معاينة", "eye")]
FRONT, ARTICLES, END, PDF = range(4)
_MEETING_FIELDS = (
    "name", "number", "number_num", "date", "time", "time_digital",
    "academic_year", "approval_text", "invitees", "closing_notes",
)
PREVIEW_PPI = 144
_ASSETS = Path(__file__).resolve().parent / "assets"


def _spell():
    """The spell checker, imported when first used."""
    import spell_check

    return spell_check


def _position(items, item) -> int:
    """Where this very object is: two new topics or members are equal, not the same."""
    return next(i for i, x in enumerate(items) if x is item)


def _font_args() -> list[str]:
    # with bundled fonts, typst uses only those: the same PDF on every machine
    fonts = typst_font_dir()
    return ["--font-path", str(fonts), "--ignore-system-fonts"] if fonts else []


class App:
    AUTOSAVE_SECONDS = 20.0  # a copy of unsaved changes is kept this often, to bring them back after a crash

    def __init__(self) -> None:
        self.recovery_pending = False  # a copy from an earlier run waits for an answer: nothing overwrites it meanwhile
        self.autosave_at = 0.0
        self.autosaved = None  # the fingerprint of the meeting in the last copy
        self.meeting = Meeting()
        self.loaded_path: Path | None = None
        self.saved_fingerprint = logic._meeting_fingerprint(self.meeting)
        self.pages: list[Path] = []
        self.page_total = 0  # pages of the exported PDF, whichever way they are shown
        self.textures: list[int] = []
        self.pdf_path: Path | None = None
        self.history: list[tuple[str, str, str]] = []
        self.expanded: set[int] = set()
        self.filter_open = False  # the filter of the topics of the open meeting
        self.slash_at = 0.0
        self.undo_stack: list = []  # (label, do, undo) of what changed the structure: members, topics, tables
        self.redo_stack: list = []
        self.filter_text = ""
        self.check_status: dict[int, int] = {}
        self.spell_all_status: str | None = None
        self.dialogs: list[int] = []
        self.dialog_sizes: dict[int, dict] = {}  # the size each open dialog asked for
        self.update: dict = {}
        self.info = get_app_info()
        self.rows: dict[int, dict] = {}  # widgets of each article, by id(article)
        self.press = None  # where the mouse went down on a drag handle
        self.column_drag = None  # a column of the table editor being widened with its handle
        self.compiling = False
        self.window = r.R_INVALID_ID
        self.bold = None

    # --- start ---------------------------------------------------------------

    def run(self) -> None:
        self.start()
        while r.Rwait_frame(-1.0):
            pass
        r.Rshutdown()

    def start(self) -> None:
        """Opens the window; run() then draws it until it is closed."""
        if not r.Rinit(r.R_BACKEND_DEFAULT):
            sys.exit("cannot start Raven (a Vulkan driver is needed)")
        ui.on_error = lambda text: self.notify(text, "negative")
        r.Rlocale_set_language("ar")
        r.Rset_layout_direction(r.R_DIRECTION_RTL)
        underline.install()
        # the dictionary takes a moment to read: do it before it is first needed
        threading.Thread(target=lambda: _spell().is_available(), daemon=True).start()
        self._load_fonts()
        self._apply_theme()
        self.window = r.Rwindow_create(APP_DISPLAY_NAME, 900, 700, r.R_WINDOW_DEFAULT)
        r.Rwindow_set_min_size(self.window, 640, 480)
        self._set_icon()
        self._build()
        self._hook = r.RWindowEventHook(self._on_window_event)
        r.Rwindow_set_event_hook(self.window, self._hook)
        self._close = r.RWindowCloseCallback(self._on_close)
        r.Rwindow_set_close_callback(self.window, self._close)
        self._resize = r.RWindowResizeCallback(self._on_resize)
        r.Rwindow_set_resize_callback(self.window, self._resize)
        self._resize_done_cb = r.RTimerCallback(lambda timer, user: self._resize_done())
        self.resize_timer = None
        self._timer = r.RTimerCallback(lambda timer, user: self._periodic())
        r.Rtimer_create(0.7, True, self._timer)
        # the dialogs follow the size of the window: the callback of the window tells, and this looks as well
        self.watched_size = None
        self._size_timer = r.RTimerCallback(lambda timer, user: self._watch_size())
        r.Rtimer_create(0.12, True, self._size_timer)
        self.recovery_pending = recovery.load_recovery() is not None
        ui.later(0.5, self.offer_recovery)
        if not os.environ.get("MEETING_MINUTES_NO_UPDATE_CHECK"):
            threading.Thread(target=self._check_for_update, daemon=True).start()

    def _load_fonts(self) -> None:
        _label, regular_file, bold_file = UI_FONTS[load_ui_font()]
        regular, bold = _ASSETS / regular_file, _ASSETS / bold_file
        self.font = r.Rfont_create_from_file(str(regular))
        if self.font == r.R_INVALID_ID:
            sys.exit(f"cannot load the font {regular}")
        r.Rfont_set_fallback(self.font, r.Rfont_get_default())
        if not getattr(self, "symbols_loaded", False):
            # symbols the fonts do not have, such as the brackets of the table markers
            r.Rfont_set_fallback(r.Rfont_get_default(), r.Rfont_create_from_file(str(_ASSETS / "ui_fonts" / "DejaVuSans.ttf")))
            self.symbols_loaded = True
        r.Rfont_set_fallback(r.Rfont_get_monospace(), self.font)
        self.bold = r.Rfont_create_from_file(str(bold))
        if self.bold == r.R_INVALID_ID:
            self.bold = self.font

    def _set_icon(self) -> None:
        png = _ASSETS / "meeting-minutes.png"
        if not png.is_file():
            return
        pixels, width, height = r.Rimage_decode(png.read_bytes())
        if pixels:
            r.Rwindow_set_icon(self.window, pixels, width, height)
            r.Rpixels_free(pixels)

    def _apply_theme(self) -> None:
        dark = load_theme() == "dark"
        look = {"flat": (r.R_LOOK_RAVEN_DARK, r.R_LOOK_RAVEN_LIGHT),
                "glass": (r.R_LOOK_RAVEN_GLASS_DARK, r.R_LOOK_RAVEN_GLASS_LIGHT),
                "native": (r.R_LOOK_NATIVE_DARK, r.R_LOOK_NATIVE_LIGHT)}[load_look()]
        r.Rlook_set(look[0] if dark else look[1])
        accent = (0x3D, 0x8B, 0xD8) if dark else (0x19, 0x76, 0xD2)
        r.Rtheme_set_accent(*(c / 255 for c in accent))
        r.Rtheme_set_font(self.font)
        r.Rtheme_set_metric(r.R_METRIC_FONT_SIZE, 15.0)
        r.Rtheme_set_metric(r.R_METRIC_CONTROL_HEIGHT, 34.0)

    def title(self, text, size=17):
        return ui.label(text, size=size, bold=True, bold_font=self.bold)

    def muted(self, text, **kw):
        kw.setdefault("size", 13)
        return ui.label(text, role=r.R_COLOR_TEXT_PLACEHOLDER, wrap=True, **kw)

    # --- frame of the window -------------------------------------------------

    def _build(self) -> None:
        self.toast = r.Rwidget_create(r.R_WIDGET_TOAST)
        self.toast_action = lambda toast, _user=None: self.undo()  # the "تراجع" button of a message
        r.Rtoast_set_action_callback(self.toast, self.toast_action)
        self.header = ui.hbox(spacing=2)
        self.tab_bar = ui.hbox(spacing=4, pad=(8, 4, 8, 4))
        self.switcher = r.Rwidget_create(r.R_WIDGET_SWITCHER)
        r.Rslot_set_fill(self.switcher, 1.0)
        self.page_boxes = []
        for _ in TABS:
            box = ui.vbox(spacing=12, pad=16)
            self.page_boxes.append(box)
            # the preview is not in a scroll box: the viewer scrolls itself and fills what the window leaves it
            ui.add(self.switcher, box if len(self.page_boxes) - 1 == PDF else ui.scroll(box))
        self.status = ui.button("جاهز", self.show_history, style="flat", halign=r.R_HALIGN_LEFT)
        self.root = ui.vbox(
            ui.border(self.header, padding=(8, 6, 8, 6), background=ui.color(r.R_COLOR_HEADER), radius=0),
            self.tab_bar,
            ui.separator(),
            self.switcher,
            ui.separator(),
            self.status,
            spacing=0,
        )
        overlay = r.Rwidget_create(r.R_WIDGET_OVERLAY)
        ui.add(overlay, self.root)
        ui.add(overlay, self.toast)
        r.Rslot_set_halign(self.toast, r.R_HALIGN_CENTER)
        r.Rslot_set_valign(self.toast, r.R_VALIGN_BOTTOM)
        r.Rslot_set_padding(self.toast, 0.0, 0.0, 0.0, 48.0)
        r.Rwindow_set_content(self.window, overlay)
        self.active_tab = FRONT
        self._build_header()
        self._build_tabs()
        self.refresh_all()

    def _build_header(self) -> None:
        ui.clear(self.header)
        dirty = self.is_dirty()
        ui.add(self.header, ui.label(APP_DISPLAY_NAME, size=18, bold=True, bold_font=self.bold, pad=(8, 0, 8, 0)))
        ui.add(self.header, ui.spacer())
        if self.update.get("url"):
            ui.add(self.header, ui.button("", lambda: r.Ropen_url(self.update["url"]), icon_name="download",
                                          style="primary", tooltip=f"تحديث متوفر: {self.update['tag']}"))
        for name, tip, action, shown in (
            ("file", "اجتماع جديد  —  Ctrl+Shift+N", self.new_meeting, "default"),
            ("open", "فتح  —  Ctrl+O", self.open_meeting, "default"),
            ("save", "حفظ  —  Ctrl+S", self.save, "dirty"),
            ("clock", "الاجتماعات الأخيرة  —  Ctrl+R", self.open_recent, "default"),
            ("download", "تصدير PDF  —  Ctrl+E", self.compile, "default"),
        ):
            style = "primary" if shown == "dirty" and dirty else "flat"
            ui.add(self.header, ui.button("", action, icon_name=name, style=style, tooltip=tip, name=f"top-{name}"))
        more = ui.button("", None, icon_name="more-vertical", style="flat", tooltip="المزيد", name="top-more")
        self._on_click(more, lambda: self.more_menu(more))
        ui.add(self.header, more)
        self.header_dirty = dirty

    def _on_click(self, widget, function) -> None:
        ui._handlers[("click", widget)] = function
        r.Rbutton_set_clicked_callback(widget, ui._click_cb)

    def active_count(self) -> int:
        """The topics that are in the minutes: the withdrawn ones are not counted."""
        return sum(1 for a in self.meeting.articles if not a.withdrawn)

    def _build_tabs(self) -> None:
        ui.clear(self.tab_bar)
        count = self.active_count()
        for index, (text, icon_name) in enumerate(TABS):
            if index == ARTICLES and count:
                text = f"{text} ({count})"
            ui.add(self.tab_bar, ui.button(text, lambda i=index: self.switch_tab(i), icon_name=icon_name,
                                           style="primary" if index == self.active_tab else "flat", fill=1,
                                           name=f"tab-{index}"))
        self.tab_count = count

    def switch_tab(self, index: int) -> None:
        self.active_tab = index
        r.Rswitcher_set_index(self.switcher, index)
        if index == END:
            self.build_end()  # the signature table follows the names typed in the first tab
        self._build_tabs()

    def _periodic(self) -> None:
        self.autosave()
        if self.is_dirty() != self.header_dirty:
            self._build_header()
        if self.active_count() != self.tab_count:
            self._build_tabs()
        ui.prune()

    def refresh_all(self) -> None:
        self.build_front()
        self.build_articles()
        self.build_end()
        self.build_preview()

    # --- notifications and dialogs -------------------------------------------

    def notify(self, message: str, kind: str = "info", seconds: float = 4.0) -> None:
        self.history.append((time.strftime("%H:%M:%S"), message, kind))
        first_line = message.split("\n")[0]
        r.Rbutton_set_text(self.status, first_line if len(first_line) < 90 else first_line[:89] + "…")
        toast_kind = {"positive": r.R_TOAST_SUCCESS, "negative": r.R_TOAST_ERROR, "warning": r.R_TOAST_WARNING}
        r.Rtoast_show_kind(self.toast, message[:300], toast_kind.get(kind, r.R_TOAST_INFO), float(seconds))

    def dialog(self, heading: str, *children, width=420, height=-1, on_closed=None) -> int:
        """Opens a dialog and returns its widget (close it with close_dialog)."""
        card = ui.border(
            ui.vbox(self.title(heading), *children, spacing=10),
            padding=16, background=ui.color(r.R_COLOR_POPUP), radius=10,
            width=min(width, self.window_size()[0] - 48), height=height,
        )
        self.dialogs.append(card)
        # what it was asked for, to follow the window when this changes size
        window_width, window_height = self.window_size()
        shown = min(width, window_width - 48)
        # one that fills the window in a direction follows it in that direction; the others keep their size
        self.dialog_sizes[card] = {
            "width": width, "height": height,
            "wide": width >= window_width - 140, "margin_w": window_width - shown,
            "tall": height > 0 and height >= window_height - 130, "margin": window_height - height,
        }

        def closed(_result):
            if card in self.dialogs:
                self.dialogs.remove(card)
            self.dialog_sizes.pop(card, None)
            if on_closed is not None:
                on_closed()

        ui.open_dialog(self.window, card, closed)
        return card

    def close_dialog(self, card: int) -> None:
        if r.Rwidget_is_valid(card):
            r.Rdialog_close(card, 0)

    def window_size(self) -> tuple[int, int]:
        return r.Rwindow_get_size(self.window)

    def buttons_row(self, *buttons):
        return ui.hbox(ui.spacer(), *buttons, spacing=8)

    def confirm(self, heading: str, message: str, ok_text: str, on_ok) -> None:
        def accept():
            self.close_dialog(card)
            on_ok()

        card = self.dialog(
            heading,
            ui.label(message, wrap=True),
            self.buttons_row(
                ui.button("إلغاء", lambda: self.close_dialog(card), style="flat"),
                ui.button(ok_text, accept, style="primary", name="confirm-ok"),
            ),
        )

    def menu(self, anchor: int, entries, width=230, at=None) -> None:
        """A small menu under a button. entries: (text, icon, action) or (text, icon, action, remove)."""
        rows = ui.vbox(spacing=2)
        card = ui.border(rows, padding=6, background=ui.color(r.R_COLOR_POPUP),
                         outline=ui.color(r.R_COLOR_POPUP_BORDER), width=width)

        def run(action):
            r.Rpopup_close(card, 0)
            action()

        for entry in entries:
            text, icon_name, action = entry[:3]
            if action is None:
                ui.add(rows, self.muted(text, pad=6))
                continue
            row = ui.hbox(ui.button(text, lambda a=action: run(a), icon_name=icon_name, style="flat", fill=1, align="start", name=f"menu-{icon_name}"), spacing=2)
            if len(entry) > 3:
                ui.add(row, ui.button("", lambda a=entry[3]: run(a), icon_name="close", style="flat", tooltip="حذف القالب"))
            ui.add(rows, row)
        self.open_menu = card  # (for the tests, which find its entries here)
        if at is not None:
            ui.open_popup(self.window, card, at[0], at[1])
            return
        x, y, _w, h = r.Rwidget_get_rect(anchor)
        ui.open_popup(self.window, card, x, y + h + 2)

    # --- dirty state ---------------------------------------------------------

    def is_dirty(self) -> bool:
        return logic._meeting_fingerprint(self.meeting) != self.saved_fingerprint

    def mark_clean(self) -> None:
        self.saved_fingerprint = logic._meeting_fingerprint(self.meeting)
        if not self.recovery_pending:  # what was kept is saved now (or given up)
            recovery.clear_recovery()
            self.autosaved = None

    def autosave(self) -> None:
        """Keeps a copy of the unsaved changes, apart from the saved files."""
        if self.recovery_pending or not self.is_dirty():
            return
        fingerprint = logic._meeting_fingerprint(self.meeting)
        if fingerprint == self.autosaved or time.monotonic() - self.autosave_at < self.AUTOSAVE_SECONDS:
            return
        try:
            recovery.save_recovery(self.meeting, self.loaded_path)
        except OSError:
            return  # not worth a message every few seconds: the next try may work
        self.autosaved, self.autosave_at = fingerprint, time.monotonic()

    def offer_recovery(self) -> None:
        """At start: a copy left by a run that did not end well is offered back."""
        found = recovery.load_recovery()
        if found is None:
            self.recovery_pending = False
            return
        copy, path, when = found
        saved = None
        if path is not None and logic._is_meeting_dir(path):
            try:
                saved = read_meeting(path)
                saved.number_num = logic._normalize_meeting_number(saved.number_num)
            except (OSError, UnicodeDecodeError):
                saved = None
        base = saved if saved is not None else Meeting()
        if logic._meeting_fingerprint(copy) == logic._meeting_fingerprint(base):
            recovery.clear_recovery()  # nothing in it that is not saved
            self.recovery_pending = False
            return

        def restore():
            self.close_dialog(card)
            self.replace_meeting(copy, path)
            self.refresh_all()
            self._build_tabs()
            self.switch_tab(FRONT)
            self.saved_fingerprint = logic._meeting_fingerprint(base)  # what is on disk: the copy is not saved yet
            self.recovery_pending = False
            self.notify("استُعيدت التغييرات غير المحفوظة. احفظ الاجتماع لتثبيتها.", "positive", 6)

        def discard():
            self.close_dialog(card)
            recovery.clear_recovery()
            self.recovery_pending = False

        name = (copy.name or "").strip() or "اجتماع جديد"
        stamp = time.strftime("%H:%M  %Y/%m/%d", time.localtime(when))
        card = self.dialog(
            "استعادة تغييرات غير محفوظة",
            ui.label(f"وُجدت نسخة غير محفوظة من «{name}» (آخر نسخة: {stamp}). يبدو أن التطبيق أُغلق قبل الحفظ. هل تريد استعادتها؟", wrap=True),
            self.buttons_row(ui.button("تجاهل", discard, style="flat", name="recovery-discard"),
                             ui.button("استعادة", restore, style="primary", name="recovery-restore")),
            on_closed=lambda: setattr(self, "recovery_pending", False),
        )

    def _on_close(self, window, user) -> int:
        if not self.is_dirty():
            return 1
        self.confirm("تغييرات غير محفوظة", "يوجد اجتماع بتغييرات غير محفوظة. هل تريد الإغلاق دون حفظ؟",
                     "إغلاق دون حفظ", lambda: (recovery.clear_recovery(), r.Rquit(0)))
        return 0

    # --- front matter --------------------------------------------------------

    def build_front(self) -> None:
        page = self.page_boxes[FRONT]
        ui.clear(page)
        m = self.meeting
        ui.add(page, ui.hbox(
            self.title("بيانات الاجتماع"), ui.spacer(),
            ui.button("حفظ كقالب", self.save_meeting_template, icon_name="star", style="flat",
                      tooltip="حفظ بيانات المجلس والأعضاء كقالب لاجتماعات لاحقة"),
        ))

        self.marks = {}  # the fields of the form: where their note and red outline are
        self.show_errors = False

        def field(key, text, widget, **kw):
            """A field with its name above it and a line of notes below (the line keeps its height)."""
            outer = ui.border(widget, padding=2, radius=9)
            note = ui.label("", size=12, role=r.R_COLOR_TEXT_PLACEHOLDER, height=18)
            self.marks[key] = {"outer": outer, "note": note, "info": "", "widget": widget}
            return ui.vbox(self.muted(text, size=13), outer, note, spacing=3, **kw)

        def info(key, text):
            self.marks[key]["info"] = text
            self.refresh_marks()

        def set_name(text):
            self.set_name(text)
            self.refresh_marks()

        def set_year(text):
            m.academic_year = text
            self.refresh_marks()

        def set_number(text):
            m.number_num = text
            logic._sync_number_word(m)
            info("number", f"يكتب في المحضر: الجلسة {m.number}" if m.number else "")

        def set_date(text):
            m.date = text
            iso = logic._date_from_display(text)
            info("date", logic._arabic_full_date(iso) if iso else ("نص حر: سيُكتب في المحضر كما هو" if text.strip() else ""))

        def set_time(text):
            text = (text or "").strip()
            parsed = logic._parse_time_text(text) if text else ""
            if parsed is None:
                # not a time the app reads (an older meeting, or its own wording): kept as written
                m.time_digital, m.time = "", text
            else:
                m.time_digital = parsed
                logic._sync_time_phrase(m)
            info("time", self.time_note())

        iso = logic._date_from_display(m.date)
        date_input = ui.text_input(m.date, set_date, fill=1, name="date", placeholder="اليوم / الشهر / السنة م")
        time_input = ui.combo(logic._time_choices(), self.time_text(), set_time, editable=True, name="time")

        def picked_date(year, month, day):
            text = logic._date_to_display(f"{year}-{month:02d}-{day:02d}")
            r.Rtext_input_set_text(date_input, text)
            set_date(text)

        committee = ui.combo(self.known_committees(), m.name, set_name, editable=True, name="committee")
        year = ui.text_input(m.academic_year, set_year, name="year", placeholder="مثال: 1448هـ")
        number = ui.text_input(m.number_num, set_number, name="number")
        picker = ui.date_picker(picked_date, tuple(map(int, iso.split("-"))) if iso else None, width=140, name="datepick")
        ui.add(page, ui.hbox(
            field("name", "اسم المجلس / اللجنة", committee, fill=3),
            field("year", "السنة الأكاديمية", year, fill=1),
            spacing=12,
        ))
        ui.add(page, ui.hbox(
            field("number", "رقم الجلسة", number, fill=2),
            field("date", "التاريخ", ui.hbox(date_input, picker, spacing=6), fill=5),
            field("time", "الوقت", time_input, fill=3),
            spacing=12,
        ))
        set_number(m.number_num)
        set_date(m.date)
        info("time", self.time_note())
        self.refresh_marks()

        ui.add(page, ui.hbox(self.title("الأعضاء"), ui.spacer(),
                             ui.button("إضافة عضو", self.add_member, icon_name="add", name="add-member")))
        self.members_box = ui.vbox(spacing=6)
        ui.add(page, self.members_box)
        self.build_members()

    def set_name(self, text: str) -> None:
        self.meeting.name = text

    # what the form needs: any of these stops a save
    _BLOCKING = ("name", "year", "number", "date", "time")

    def front_problems(self) -> dict[str, str]:
        m = self.meeting
        problems = {}
        if not (m.name or "").strip():
            problems["name"] = "اسم المجلس مطلوب"
        if not (m.academic_year or "").strip():
            problems["year"] = "السنة الأكاديمية مطلوبة"
        number = logic._normalize_meeting_number(m.number_num)
        if not number:
            problems["number"] = "رقم الجلسة مطلوب"
        elif not number.isdigit():
            problems["number"] = "رقم الجلسة يجب أن يكون عدداً صحيحاً"
        if not (m.date or "").strip():
            problems["date"] = "التاريخ مطلوب"
        if not ((m.time_digital or "").strip() or (m.time or "").strip()):
            problems["time"] = "الوقت مطلوب"
        return problems

    def time_text(self) -> str:
        """What the time field shows: the time as the app writes it, or the older text as it was."""
        m = self.meeting
        return logic._time_display(m.time_digital) if (m.time_digital or "").strip() else (m.time or "")

    def time_note(self) -> str:
        m = self.meeting
        if not (m.time or "").strip():
            return ""
        if (m.time_digital or "").strip():
            return f"يكتب في المحضر: {m.time}"
        return "نص حر: سيُكتب في المحضر كما هو"

    def blocking_problems(self) -> dict[str, str]:
        return {key: text for key, text in self.front_problems().items() if key in self._BLOCKING}

    def refresh_marks(self) -> None:
        """Notes under the fields, and a red outline round those with a problem. A missing
        field is marked only after a save was refused; a field that is badly written, at once."""
        marks = getattr(self, "marks", None)
        if not marks:
            return
        problems = self.front_problems()
        for key, mark in marks.items():
            problem = problems.get(key)
            # an empty field is shown as missing only once a save was refused; a field written badly, at once
            missing = bool(problem) and problem.endswith(("مطلوب", "مطلوبة"))
            shown = problem if problem and (self.show_errors or not missing) else None
            r.Rborder_set_outline(mark["outer"], 1.5 if shown else 0.0, *ui.color(r.R_COLOR_DANGER))
            r.Rlabel_set_text(mark["note"], shown or mark["info"])
            r.Rlabel_set_color(mark["note"], *ui.color(r.R_COLOR_DANGER if shown else r.R_COLOR_TEXT_PLACEHOLDER))

    def refuse_save(self, problems: dict[str, str]) -> None:
        """Shows what is missing: the form opens, marks the fields and puts the cursor in the first."""
        self.show_errors = True
        self.switch_tab(FRONT)
        self.refresh_marks()
        for key in self._BLOCKING:
            if key in problems and key in self.marks:
                r.Rwidget_focus(self.marks[key]["widget"])
                break
        missing = [text.removesuffix(" مطلوب").removesuffix(" مطلوبة") for text in problems.values() if text.endswith(("مطلوب", "مطلوبة"))]
        others = [text for text in problems.values() if not text.endswith(("مطلوب", "مطلوبة"))]
        message = ("الرجاء تعبئة: " + "، ".join(missing)) if missing else ""
        self.notify("\n".join(filter(None, [message, *others])), "negative")

    def build_members(self) -> None:
        ui.clear(self.members_box)
        if not self.meeting.members:
            ui.add(self.members_box, self.muted("لا يوجد أعضاء بعد. اضغط + لإضافة عضو."))
            return
        for index, member in enumerate(self.meeting.members):
            ui.add(self.members_box, ui.hbox(
                ui.label(f"{index + 1}.", width=26),
                ui.text_input(member.name, lambda t, x=member: setattr(x, "name", t), placeholder="الاسم", fill=1, name=f"member-{index}"),
                ui.text_input(member.role, lambda t, x=member: setattr(x, "role", t), placeholder="الصفة", width=100),
                ui.combo(ATTENDANCE_OPTIONS, member.attendance, lambda t, x=member: setattr(x, "attendance", t), width=116),
                ui.text_input(member.excuse, lambda t, x=member: setattr(x, "excuse", t), placeholder="سبب التغيب", width=120),
                ui.button("", lambda x=member: self.remove_member(x), icon_name="delete", style="flat", tooltip="حذف"),
                spacing=6,
            ))

    # --- undo ----------------------------------------------------------------

    def record(self, label: str, do, undo, undoable_message: str | None = None) -> None:
        """Does the action and keeps how to take it back (Ctrl+Z) and to do it again (Ctrl+Shift+Z)."""
        do()
        self.undo_stack.append((label, do, undo))
        del self.undo_stack[:-50]
        self.redo_stack.clear()
        if undoable_message:
            self.notify_with_undo(undoable_message)

    def notify_with_undo(self, message: str) -> None:
        r.Rtoast_set_action_text(self.toast, "تراجع")
        self.notify(message, "info", 8)
        r.Rtoast_set_action_text(self.toast, "")

    def undo(self) -> None:
        if not self.undo_stack:
            self.notify("لا يوجد ما يُتراجع عنه.", "info", 2)
            return
        entry = self.undo_stack.pop()
        entry[2]()
        self.redo_stack.append(entry)
        self.notify(f"تراجع: {entry[0]}", "info", 3)

    def redo(self) -> None:
        if not self.redo_stack:
            self.notify("لا يوجد ما يُعاد.", "info", 2)
            return
        entry = self.redo_stack.pop()
        entry[1]()
        self.undo_stack.append(entry)
        self.notify(f"إعادة: {entry[0]}", "info", 3)

    def refresh_members(self) -> None:
        self.build_members()
        self.build_end()

    def add_member(self) -> None:
        member = Member()

        def do():
            self.meeting.members.append(member)
            self.refresh_members()

        def undo():
            del self.meeting.members[_position(self.meeting.members, member)]
            self.refresh_members()

        self.record("إضافة عضو", do, undo)

    def remove_member(self, member: Member) -> None:
        index = _position(self.meeting.members, member)

        def do():
            del self.meeting.members[_position(self.meeting.members, member)]
            self.refresh_members()

        def undo():
            self.meeting.members.insert(index, member)
            self.refresh_members()

        self.record("حذف عضو", do, undo, undoable_message="حُذف العضو")

    # --- articles ------------------------------------------------------------

    def build_articles(self) -> None:
        page = self.page_boxes[ARTICLES]
        ui.clear(page)
        style = {"clean": "primary", "errors": "primary"}.get(self.spell_all_status, "flat")
        spell = ui.button("", self.check_all, icon_name="check", style=style, tooltip="التدقيق الإملائي لكل المواضيع  —  Ctrl+P", name="spell-all")
        if self.spell_all_status:
            role = r.R_COLOR_SUCCESS if self.spell_all_status == "clean" else r.R_COLOR_WARNING
            r.Rwidget_set_color(spell, r.R_COLOR_ACCENT, *ui.color(role))
        finder = ui.button("", self.toggle_filter, icon_name="search", style="primary" if self.filter_open else "flat",
                           tooltip="تصفية مواضيع هذا الاجتماع", name="filter-toggle")
        templates = ui.button("", None, icon_name="star", style="flat", tooltip="إضافة من قالب", name="templates")
        self._on_click(templates, lambda: self.templates_menu(templates))
        ui.add(page, ui.hbox(
            self.title("المواضيع"), ui.spacer(), finder, spell, templates,
            ui.button("إضافة موضوع", self.add_article, icon_name="add", name="add-article", tooltip="Ctrl+N"),
        ))
        self.filter_count = None
        if self.filter_open:
            self.filter_count = self.muted("")
            field = ui.text_input(self.filter_text, self.set_filter, placeholder="اكتب كلمات من عنوان الموضوع أو نصه أو قراره...", fill=1, name="filter-field")
            ui.add(page, ui.hbox(field, self.filter_count, spacing=8))
        self.rows = {}
        if not self.meeting.articles:
            ui.add(page, self.muted("لا توجد مواضيع بعد. اضغط + لإضافة موضوع."))
        for index, article in enumerate(self.meeting.articles):
            ui.add(page, self.article_row(index, article))
        self.apply_filter()

    def open_filter(self) -> None:
        """The filter of the topics: shown, empty or not, with the cursor in it."""
        self.switch_tab(ARTICLES)
        if not self.filter_open:
            self.toggle_filter()
            return
        r.Rwidget_focus(r.Rwidget_find(self.window, "filter-field"))

    def toggle_filter(self) -> None:
        self.filter_open = not self.filter_open
        if not self.filter_open:
            self.filter_text = ""
        self.build_articles()
        if self.filter_open:
            r.Rwidget_focus(r.Rwidget_find(self.window, "filter-field"))

    def set_filter(self, text: str) -> None:
        if time.time() - self.slash_at < 1.0:
            self.slash_at = 0.0
            if text.endswith("/"):
                text = text[:-1]
                r.Rtext_input_set_text(r.Rwidget_find(self.window, "filter-field"), text)
        self.filter_text = text
        self.apply_filter()

    def apply_filter(self) -> None:
        """Hides the topics that do not match; they keep their numbers and are still there."""
        articles = self.meeting.articles
        query = self.filter_text if self.filter_open else ""
        shown = 0
        for article in articles:
            row = self.rows.get(id(article))
            if row is None:
                continue
            match = logic._article_matches(article, query)
            shown += match
            r.Rwidget_set_visibility(row["card"], r.R_VISIBLE if match else r.R_COLLAPSED)
        if self.filter_count is not None and r.Rwidget_is_valid(self.filter_count):
            r.Rlabel_set_text(self.filter_count, f"{shown} من {len(articles)}" if query.strip() else "")

    def article_name(self, index: int, article: Article) -> str:
        return (article.title or f"موضوع جديد {index + 1}").strip().replace("\n", " ")

    def article_title(self, index: int, article: Article) -> str:
        return f"{index + 1}. {self.article_name(index, article)}"

    def minutes_number(self, index: int) -> int:
        """The number the topic has in the minutes: the withdrawn ones are not counted."""
        return sum(1 for a in self.meeting.articles[: index + 1] if not a.withdrawn)

    def toggle_withdrawn(self, article: Article) -> None:
        withdraw = not article.withdrawn

        def set_to(value):
            def run():
                article.withdrawn = value
                self.refresh_articles()
            return run

        self.record("سحب موضوع" if withdraw else "إعادة موضوع", set_to(withdraw), set_to(not withdraw),
                    undoable_message="سُحب الموضوع: لن يظهر في المحضر" if withdraw else "أُعيد الموضوع إلى المحضر")

    def article_row(self, index: int, article: Article) -> int:
        key = id(article)
        status = self.check_status.get(key)
        role = r.R_COLOR_ACCENT if status is None else (r.R_COLOR_SUCCESS if status == 0 else r.R_COLOR_WARNING)
        opened = key in self.expanded

        # the number is a badge in the colour of the status; the title keeps the colour of the text
        gone = article.withdrawn
        text = ui.label(self.article_name(index, article), bold=True, bold_font=self.bold, fill=1,
                        role=r.R_COLOR_TEXT_PLACEHOLDER if gone else None)
        arrow = ui.icon("chevron-down" if opened else "chevron-left", size=16, role=r.R_COLOR_TEXT_PLACEHOLDER)
        if gone:
            role = r.R_COLOR_TEXT_PLACEHOLDER
        tint = ui.color(role)
        badge = ui.border(ui.label("—" if gone else str(self.minutes_number(index)), bold=True, bold_font=self.bold, role=role, halign=r.R_HALIGN_CENTER),
                          padding=(8, 2, 8, 2), radius=7, background=(*tint[:3], 0.16), valign=r.R_VALIGN_CENTER, width=34)
        head = ui.button("", lambda: self.toggle_article(article), style="flat", fill=1, name=f"article-{index}")
        tag = [ui.label("مسحوب", size=13, role=r.R_COLOR_WARNING, name=f"withdrawn-{index}")] if gone else []
        ui.add(head, ui.hbox(badge, text, *tag, arrow, spacing=10))
        handle = ui.border(ui.icon("menu", size=16, role=r.R_COLOR_TEXT_PLACEHOLDER), padding=6,
                           valign=r.R_VALIGN_CENTER, tooltip="اسحب لتغيير الترتيب")
        r.Rwidget_set_cursor(handle, r.R_CURSOR_MOVE)
        ui.on_event(handle, lambda event, a=article, h=handle: self.handle_event(event, a, h))
        kebab = ui.button("", None, icon_name="more-vertical", style="flat", name=f"article-menu-{index}")
        self._on_click(kebab, lambda: self.menu(kebab, [
            ("إعادة الموضوع إلى المحضر" if article.withdrawn else "سحب الموضوع", "refresh" if article.withdrawn else "close",
             lambda: self.toggle_withdrawn(article)),
            ("حفظ كقالب", "star", lambda: self.save_article_template(article)),
            ("حذف الموضوع", "delete", lambda: self.remove_article(article)),
        ]))
        body = ui.vbox(spacing=8, pad=(34, 4, 34, 8))
        card = ui.border(
            ui.vbox(ui.hbox(handle, head, kebab, spacing=4), body, spacing=4),
            padding=6, outline=ui.color(r.R_COLOR_SEPARATOR),
            background=ui.color(r.R_COLOR_PANEL) if opened else None,
        )
        ui.on_drop(card, lambda event, a=article: self.drop_article(event, a))
        self.rows[key] = {"card": card, "body": body, "title": text, "arrow": arrow}
        r.Rwidget_set_visibility(body, r.R_VISIBLE if opened else r.R_COLLAPSED)  # closed: no empty strip under the title
        if opened:
            self.fill_article(article)
        return card

    def toggle_article(self, article: Article, opened: bool | None = None) -> None:
        key = id(article)
        opened = key not in self.expanded if opened is None else opened
        row = self.rows.get(key)
        if row is None:
            return
        if opened:
            self.expanded.add(key)
        else:
            self.expanded.discard(key)
        # the fields are made when a topic is first opened: a long agenda stays quick
        ui.clear(row["body"])
        r.Rwidget_set_visibility(row["body"], r.R_VISIBLE if opened else r.R_COLLAPSED)
        if opened:
            self.fill_article(article)
        r.Rimage_set_texture(row["arrow"], r.Ricon_get("chevron-down" if opened else "chevron-left"))
        panel = ui.color(r.R_COLOR_PANEL) if opened else (0.0, 0.0, 0.0, 0.0)
        r.Rborder_set_background(row["card"], *panel)

    def fill_article(self, article: Article) -> None:
        row = self.rows[id(article)]
        box = row["body"]
        index = _position(self.meeting.articles, article)
        chars = max(40, (self.window_size()[0] - 140) // 8)

        def set_title(text):
            article.title = text
            r.Rlabel_set_text(row["title"], self.article_name(_position(self.meeting.articles, article), article))

        display, sources = logic._body_to_display(article.body or "")
        body_editor = ui.editor(
            display, lambda t: setattr(article, "body", logic._display_to_body(t, sources)),
            min_rows=4, max_rows=18, chars_per_row=chars, name=f"body-{index}",
        )
        row["body_editor"] = body_editor

        def heading(text, icon_name, *extra):
            return ui.hbox(ui.icon(icon_name, size=16, role=r.R_COLOR_ACCENT), ui.label(text), ui.spacer(), *extra, spacing=6)

        tool = lambda icon_name, tip, action: ui.button("", action, icon_name=icon_name, style="flat", tooltip=tip, name=f"{icon_name}-{index}")
        ui.add(box, ui.text_input(article.title, set_title, placeholder="العنوان", spell=True, name=f"title-{index}"))

        # the description with its tools and its tables: one card
        tables = find_tables(article.body)
        toolbar = heading(
            "الوصف والمناقشة", "file",
            tool("bold", "غامق", lambda: self.wrap_selection(body_editor, "*", "*")),
            tool("italic", "مائل", lambda: self.wrap_selection(body_editor, "_", "_")),
            tool("list", "قائمة نقطية", lambda: self.prefix_lines(body_editor, "- ")),
            tool("list-ordered", "قائمة مرقمة", lambda: self.prefix_lines(body_editor, "+ ")),
            tool("link", "رابط", lambda: self.insert_link(body_editor)),
            ui.button("جدول", lambda: self.table_editor(article, None), icon_name="add", style="flat",
                      tooltip="إضافة جدول. وللتعديل: انقر مرتين على علامة الجدول في النص", name=f"add-table-{index}"),
            tool("check", "التدقيق الإملائي", lambda: self.spell_check(article)),
        )
        description = [toolbar, body_editor]
        if tables:
            # only when there are tables: a line of them under the text
            chips = [self.muted("الجداول:")]
            for number, table in enumerate(tables):
                rows = max(1, len(table.cells) // max(1, table.columns))
                # the name and a pencil; the size is in the tip, and the language is a small badge
                chips.append(ui.button(f"جدول {number + 1}", lambda n=number: self.table_editor(article, n),
                                       icon_name="edit", style="flat", tooltip=f"تعديل الجدول ({rows}×{table.columns})",
                                       name=f"edit-table-{index}-{number}"))
                if table.lang:
                    chips.append(ui.border(ui.label(table.lang.upper(), size=12, bold=True, bold_font=self.bold, role=r.R_COLOR_ACCENT),
                                           padding=(5, 1, 5, 1), radius=6, background=(*ui.color(r.R_COLOR_ACCENT)[:3], 0.16),
                                           valign=r.R_VALIGN_CENTER, tooltip="لغة الجدول"))
            description.append(ui.hbox(*chips, spacing=4))
        ui.add(box, ui.border(ui.vbox(*description, spacing=6), padding=8, radius=8, outline=ui.color(r.R_COLOR_SEPARATOR)))

        # a double click on the mark of a table opens it; a right click on it has a menu of its own
        marked = {"table": None, "released": True}

        def on_body_event(event):
            if event.type == r.R_EVENT_MOUSE_DOWN and event.button == r.R_MOUSE_LEFT and event.clicks == 2:
                ui.post(lambda: self.edit_table_at_cursor(article, body_editor))
            elif event.type == r.R_EVENT_MOUSE_DOWN and event.button == r.R_MOUSE_RIGHT:
                x, y = event.x, event.y
                marked["table"], marked["released"] = None, False

                def find_mark():
                    if marked["released"]:
                        return  # too late: the button is up already, and the editor has opened its own menu
                    # the caret goes where the pointer is, as a click would put it: its line says what is under it
                    r.Rwindow_inject_mouse_move(self.window, x, y)
                    r.Rwindow_inject_mouse_button(self.window, r.R_MOUSE_LEFT, True)
                    r.Rwindow_inject_mouse_button(self.window, r.R_MOUSE_LEFT, False)
                    marked["table"] = self.table_at_cursor(body_editor)

                ui.post(find_mark)
            elif event.type == r.R_EVENT_MOUSE_UP and event.button == r.R_MOUSE_RIGHT and not marked["released"] and marked["table"] is None:
                marked["released"] = True
            elif event.type == r.R_EVENT_MOUSE_UP and event.button == r.R_MOUSE_RIGHT and marked["table"] is not None:
                number, marked["table"], marked["released"] = marked["table"], None, True
                self.menu(body_editor, [
                    ("تعديل الجدول", "edit", lambda: self.table_editor(article, number)),
                    ("حذف الجدول", "delete", lambda: self.remove_table(article, number)),
                ], width=190, at=(event.x, event.y))
                return True  # its menu stands in the place of that of the editor
            return False

        ui.on_event(body_editor, on_body_event)

        # the decision and what it rests on: another card; the related party is a line
        cards = []
        for text, icon_name, attr in (("القرار / التوصية", "check-circle", "decision"), ("مستند القرار", "copy", "legal_refs")):
            cards.append(heading(text, icon_name))
            cards.append(ui.editor(getattr(article, attr), lambda t, f=attr: setattr(article, f, t),
                                   min_rows=2, chars_per_row=chars - 6, name=f"{attr}-{index}"))
        ui.add(box, ui.border(ui.vbox(*cards, spacing=6), padding=8, radius=8, outline=ui.color(r.R_COLOR_SEPARATOR)))
        ui.add(box, ui.hbox(
            ui.icon("user", size=16, role=r.R_COLOR_ACCENT), ui.label("الجهة ذات العلاقة"),
            ui.combo(self.known_targets(), article.target, lambda t: setattr(article, "target", t),
                     editable=True, fill=1, name=f"target-{index}"),
            spacing=8,
        ))

    def table_at_cursor(self, editor: int) -> int | None:
        """The number (from 0) of the table whose mark is on the line of the caret."""
        line, _column = r.Rtext_editor_get_cursor(editor)
        lines = (r.Rtext_editor_get_text(editor) or "").split("\n")
        if not 0 <= line < len(lines):
            return None
        found = re.search(r"⟦جدول (\d+)⟧", lines[line])
        return int(found.group(1)) - 1 if found else None

    def remove_table(self, article: Article, number: int) -> None:
        tables = find_tables(article.body)
        if number >= len(tables):
            return
        spec = tables[number]
        before = article.body
        end = spec.raw_end + (1 if before[spec.raw_end: spec.raw_end + 1] == "\n" else 0)
        after = before[: spec.raw_start] + before[end:]

        def do():
            article.body = after
            self.toggle_article(article, True)

        def undo():
            if article.body != after:
                self.notify("لا يمكن التراجع عن حذف الجدول: عُدّل نص الموضوع بعده.", "warning")
                return
            article.body = before
            self.toggle_article(article, True)

        self.record("حذف جدول", do, undo, undoable_message="حُذف الجدول")

    def edit_table_at_cursor(self, article: Article, editor: int) -> None:
        """The table whose mark is on the line of the cursor (a double click on it) is edited."""
        number = self.table_at_cursor(editor)
        if number is not None:
            self.table_editor(article, number)

    def add_article(self) -> None:
        article = Article()
        self.filter_text = ""  # a new topic is empty: it would be hidden by the filter

        def do():
            self.meeting.articles.append(article)
            self.expanded.add(id(article))
            self.refresh_articles()

        def undo():
            self.expanded.discard(id(article))
            del self.meeting.articles[_position(self.meeting.articles, article)]
            self.refresh_articles()

        self.record("إضافة موضوع", do, undo)
        self.switch_tab(ARTICLES)
        r.Rwidget_scroll_into_view(self.rows[id(article)]["card"])

    def build_tabs_if_needed(self) -> None:
        if self.active_count() != self.tab_count:
            self._build_tabs()

    def refresh_articles(self) -> None:
        self.build_articles()
        self.build_tabs_if_needed()

    def remove_article(self, article: Article) -> None:
        index = _position(self.meeting.articles, article)

        def do():
            del self.meeting.articles[_position(self.meeting.articles, article)]
            self.expanded.discard(id(article))
            self.refresh_articles()

        def undo():
            self.meeting.articles.insert(index, article)
            self.refresh_articles()

        self.record("حذف موضوع", do, undo, undoable_message="حُذف الموضوع")

    def move_article(self, article: Article, to: int) -> None:
        articles = self.meeting.articles
        start = _position(articles, article)
        if not 0 <= to < len(articles) or to == start:
            return

        def do():
            articles.insert(to, articles.pop(start))
            self.build_articles()

        def undo():
            articles.insert(start, articles.pop(to))
            self.build_articles()

        self.record("نقل موضوع", do, undo)

    def move_focused_article(self, delta: int) -> bool:
        focused = r.Rwindow_get_focused_widget(self.window)
        if focused == r.R_INVALID_ID or self.active_tab != ARTICLES:
            return False
        cards = {row["card"]: key for key, row in self.rows.items()}
        widget = focused
        while widget != r.R_INVALID_ID and widget not in cards:
            widget = r.Rwidget_get_parent(widget)
        if widget == r.R_INVALID_ID:
            return False
        article = next(a for a in self.meeting.articles if id(a) == cards[widget])
        self.move_article(article, _position(self.meeting.articles, article) + delta)
        r.Rwidget_scroll_into_view(self.rows[id(article)]["card"])
        return True

    def handle_event(self, event, article: Article, handle: int) -> bool:
        if event.type == r.R_EVENT_MOUSE_DOWN:
            self.press = (event.x, event.y, article, handle)
            return True
        return False

    def watch_drag(self, event) -> None:
        """A topic is dragged once the pointer moved away from where it went down on its handle.
        Watched for the whole window: a quick pointer has left the handle by then."""
        if event.type == r.R_EVENT_MOUSE_UP:
            self.press = None
        elif event.type == r.R_EVENT_MOUSE_MOVE and self.press:
            x, y, article, handle = self.press
            if abs(event.x - x) + abs(event.y - y) > 6:
                self.press = None
                if any(a is article for a in self.meeting.articles) and r.Rwidget_is_valid(handle):
                    index = _position(self.meeting.articles, article)
                    r.Rdrag_begin(handle, "article", str(index), self.article_title(index, article))

    def drop_article(self, event, target: Article) -> bool:
        if event.drag_type != b"article":
            return False
        if event.phase == r.R_DROP_DROPPED:
            source = int(event.text.decode())
            if 0 <= source < len(self.meeting.articles):
                self.move_article(self.meeting.articles[source], _position(self.meeting.articles, target))
        return True

    # formatting of the body: what the web version did in JavaScript

    def wrap_selection(self, editor: int, prefix: str, suffix: str) -> None:
        selected = r.Rtext_editor_get_selected_text(editor) or ""
        r.Rtext_editor_insert_text(editor, prefix + selected + suffix)
        if not selected:
            line, column = r.Rtext_editor_get_cursor(editor)
            r.Rtext_editor_set_cursor(editor, line, column - len(suffix.encode()))
        r.Rwidget_focus(editor)

    def prefix_lines(self, editor: int, prefix: str) -> None:
        selection = r.Rtext_editor_get_selection(editor)
        found, first, _fc, last, last_column = selection
        line, column = r.Rtext_editor_get_cursor(editor)
        if not found:
            first = last = line
        elif last > first and last_column == 0:
            last -= 1
        for number in range(first, last + 1):
            if found and not r.Rtext_editor_get_line(editor, number):
                continue
            r.Rtext_editor_set_cursor(editor, number, 0)
            r.Rtext_editor_insert_text(editor, prefix)
        r.Rtext_editor_set_cursor(editor, line, column + len(prefix.encode()))
        r.Rwidget_focus(editor)

    def insert_link(self, editor: int) -> None:
        selected = r.Rtext_editor_get_selected_text(editor) or "النص"
        r.Rtext_editor_insert_text(editor, f'#link("https://")[{selected}]')
        line, column = r.Rtext_editor_get_cursor(editor)
        # the caret right after https://, to type the address
        r.Rtext_editor_set_cursor(editor, line, column - len(f'")[{selected}]'.encode()))
        r.Rwidget_focus(editor)

    # --- table editor --------------------------------------------------------

    def table_editor(self, article: Article, number: int | None) -> None:
        if number is None:
            spec = new_table(rows=2, columns=3)
        else:
            tables = find_tables(article.body)
            if number >= len(tables):
                self.notify("الجدول غير موجود.", "negative")
                return
            spec = tables[number]
        width, height = self.window_size()
        state = {"source": False}
        holder = ui.vbox(spacing=8, fill=1)
        tabs = ui.hbox(spacing=4)

        # the widths of the view (not the table's): from what the columns hold, then as the person sets them
        state["widths"] = None
        state["heights"] = {}  # row -> height set by dragging its handle; the others follow their text
        state["raw"] = False  # the cells as code, instead of as the text they make

        def readable(item):
            """(kind, text) of a cell that is only text, shown without its code; None to show the code."""
            if state["raw"] or item.bracketed:
                return None
            return cell_readable(item.content)
        MIN_WIDTH, MAX_WIDTH, MIN_HEIGHT, MAX_HEIGHT = 100, 380, 44, 900
        AUTO_LINES = 8

        def content_widths():
            widths = []
            for column in range(spec.columns):
                longest = 0
                position = 0
                for item in spec.cells:
                    span = max(1, min(item.colspan, spec.columns))
                    if position % spec.columns == column and span == 1:
                        view = readable(item)
                        shown = view[1] if view else item.content
                        longest = max(longest, max((len(line) for line in shown.split("\n")), default=0))
                    position += span
                widths.append(max(MIN_WIDTH, min(MAX_WIDTH, longest * 8 + 36)))
            available = width - 150
            total = sum(widths)
            if total < available:  # a small table fills the dialog
                widths = [round(w * min(1.6, available / total)) for w in widths]
            elif total > available:  # a wide one gives up what its columns have beyond the minimum
                spare = sum(w - MIN_WIDTH for w in widths)
                cut = min(1.0, (total - available) / spare) if spare else 0.0
                widths = [round(w - (w - MIN_WIDTH) * cut) for w in widths]
            return widths

        def column_widths():
            if state["widths"] is None or len(state["widths"]) != spec.columns:
                old = state["widths"] or []
                fresh = content_widths()
                state["widths"] = (old + fresh[len(old):])[: spec.columns]
            return state["widths"]

        GAP = 14  # between columns and between rows: the handles are in it, so they are on the edges

        def show_grid():
            # the grid is made again at every change: the view stays where it was
            kept = None
            previous = state.get("scroller")
            if previous is not None and r.Rwidget_is_valid(previous):
                kept = r.Rscroll_box_get_offset(previous)
            ui.clear(holder)
            widths = column_widths()
            ltr = spec.lang not in ("", "ar")  # a table in English reads from the left
            table = ui.grid()
            r.Rpanel_set_spacing(table, 0.0)  # the gaps are made below, with the handles in them
            if ltr:
                r.Rwidget_set_direction(table, r.R_DIRECTION_LTR)
            bar = (0.5, 0.5, 0.5, 0.55)
            # column handles: the first row of the grid has the number of each column and a handle in the gap after it
            by_column = {c: [] for c in range(len(widths))}  # (widget, what it is wider than the column)
            by_row: dict[int, list[int]] = {}
            ui.cell(table, ui.spacer(width=34, fill=0), 0, 0)  # the column of the row handles
            for column, column_width in enumerate(widths):
                grip = ui.border(ui.border(ui.spacer(), padding=0, radius=2, background=bar, width=4, height=22,
                                           halign=r.R_HALIGN_CENTER, valign=r.R_VALIGN_CENTER),
                                 padding=0, radius=0, width=GAP, name=f"grip-{column}")
                r.Rwidget_set_cursor(grip, r.R_CURSOR_RESIZE_H)

                def on_grip(event, c=column):
                    if event.type == r.R_EVENT_MOUSE_DOWN and event.button == r.R_MOUSE_LEFT:
                        def set_width(value, c=c):
                            state["widths"][c] = max(MIN_WIDTH, min(900, round(value)))
                            for widget, extra in by_column[c]:
                                if r.Rwidget_is_valid(widget):
                                    _x, _y, _w, height = r.Rwidget_get_rect(widget)
                                    r.Rwidget_set_size(widget, float(state["widths"][c] + extra), max(1.0, height))
                        self.column_drag = {"axis": "x", "sign": 1 if ltr else -1, "start": event.x, "size": state["widths"][c], "set": set_width, "done": show_grid}
                        return True
                    return False

                ui.on_event(grip, on_grip)
                head = ui.hbox(ui.spacer(), self.muted(str(column + 1)), ui.spacer(), grip, spacing=0, width=column_width + GAP)
                by_column[column].append((head, GAP))
                ui.cell(table, head, column + 1, 0)
            ui.cell(table, ui.spacer(height=GAP, fill=0), 1, 1)  # between the numbers and the first row
            # the rows of the table are every other row of the grid: the ones between hold the row handles
            column = row = 0
            for index, item in enumerate(spec.cells):
                span = max(1, min(item.colspan, spec.columns))
                if column + span > spec.columns:
                    column, row = 0, row + 1
                cell_width = sum(widths[column: column + span]) + GAP * (span - 1)
                manual = state["heights"].get(row)
                extra = {"grow": False, "height": float(manual)} if manual else {}
                view = readable(item)

                def edited(t, i=index, view=view, original=item.content):
                    if view is None:
                        spec.cells[i].content = t
                    else:  # a cell of text: written back as code, unchanged while its text is
                        spec.cells[i].content = original if t == view[1] else cell_from_readable(view[0], t)

                editor = ui.editor(view[1] if view else item.content, edited,
                                   min_rows=1, max_rows=AUTO_LINES,
                                   chars_per_row=max(8, (cell_width - 28) // 8), width=cell_width, name=f"cell-{index}", **extra)
                if view and view[0] == "strong":
                    r.Rtext_editor_set_font(editor, self.bold, 15.0)  # a header cell is shown in bold
                if ltr:
                    r.Rwidget_set_direction(editor, r.R_DIRECTION_LTR)
                if span == 1:
                    by_column[column].append((editor, 0))
                by_row.setdefault(row, []).append(editor)
                r.Rslot_set_halign(editor, r.R_HALIGN_LEFT)  # at the start of its column: the gap with the handle is after it
                ui.cell(table, editor, column + 1, 2 + row * 2, span)
                column += span
            for number in sorted(by_row):
                grip = ui.border(ui.border(ui.spacer(), padding=0, radius=2, background=bar, width=22, height=4,
                                           halign=r.R_HALIGN_CENTER, valign=r.R_VALIGN_CENTER),
                                 padding=0, radius=0, height=GAP, name=f"rowgrip-{number}")
                r.Rwidget_set_cursor(grip, r.R_CURSOR_RESIZE_V)

                def on_row_grip(event, n=number):
                    if event.type == r.R_EVENT_MOUSE_DOWN and event.button == r.R_MOUSE_LEFT:
                        def set_height(value, n=n):
                            state["heights"][n] = max(MIN_HEIGHT, min(MAX_HEIGHT, round(value)))
                            for widget in by_row[n]:
                                if r.Rwidget_is_valid(widget):
                                    _x, _y, w, _h = r.Rwidget_get_rect(widget)
                                    r.Rwidget_set_size(widget, max(1.0, w), float(state["heights"][n]))
                        _x, _y, _w, current = r.Rwidget_get_rect(by_row[n][0])
                        self.column_drag = {"axis": "y", "start": event.y, "size": current, "set": set_height, "done": show_grid}
                        return True
                    return False

                ui.on_event(grip, on_row_grip)
                ui.cell(table, self.muted(str(number + 1), valign=r.R_VALIGN_TOP), 0, 2 + number * 2)
                ui.cell(table, grip, 0, 3 + number * 2)
            scroller = ui.scroll(table, fill=1)
            r.Rscroll_box_set_scroll_both(scroller, True)
            state["scroller"] = scroller
            x, y = kept if kept is not None else (0.0 if ltr else 1.0e6, 0.0)  # at first it opens at the first column
            ui.post(lambda: r.Rscroll_box_set_offset(scroller, x, y) if r.Rwidget_is_valid(scroller) else None)
            ui.add(holder, scroller)
            changes = [("إضافة صف", "add", add_row), ("حذف صف", "remove", remove_row),
                       ("إضافة عمود", "add", add_column), ("حذف عمود", "remove", remove_column)]

            ui.add(holder, ui.hbox(*[
                ui.button(text, lambda f=function: (f(spec), show_grid()), icon_name=icon_name)
                for text, icon_name, function in changes
            ]))

        def show_source():
            ui.clear(holder)
            state["text"] = serialize_table(spec)
            ui.add(holder, ui.editor(state["text"], lambda t: state.update(text=t), code=True,
                                     grow=False, fill=1, name="table-source"))

        def apply_source() -> bool:
            if not state["source"] or state["text"] == serialize_table(spec):
                return True
            parsed = find_tables(state["text"])
            if not parsed:
                self.notify("لم يُعثر على جدول في المصدر.", "negative")
                return False
            spec.prelude_args, spec.columns = parsed[0].prelude_args, parsed[0].columns
            spec.cells, spec.has_hash = parsed[0].cells, parsed[0].has_hash
            spec.lang, spec.wrapped = parsed[0].lang, parsed[0].wrapped
            return True

        lang_row = ui.hbox(spacing=4)

        def show_lang():
            """The language of the table: written around it as `#context { set text(lang: ...) ... }`."""
            ui.clear(lang_row)
            ui.add(lang_row, self.muted("لغة الجدول:"))
            options = [("", "بدون"), ("ar", "العربية"), ("en", "الإنجليزية")]
            if spec.lang and spec.lang not in ("ar", "en"):
                options.append((spec.lang, spec.lang))

            def choose(code):
                before = spec.lang not in ("", "ar")
                spec.lang = code
                show_lang()
                if state["source"]:
                    show_source()
                    return
                if (code not in ("", "ar")) != before:  # the table turns round: it opens at its first column again
                    state["scroller"] = None
                show_grid()

            for code, text in options:
                ui.add(lang_row, ui.button(text, lambda c=code: choose(c), style="primary" if spec.lang == code else "flat",
                                           name=f"table-lang-{code or 'none'}"))

            def toggle_raw():
                state["raw"] = not state["raw"]
                if not state["source"]:
                    show_grid()
                show_lang()

            ui.add(lang_row, ui.spacer())
            ui.add(lang_row, ui.button("الكود", toggle_raw, icon_name="code", style="primary" if state["raw"] else "flat",
                                       tooltip="عرض الخلايا كما هي في الكود", name="table-raw"))

        def show(source: bool):
            if not source and not apply_source():
                return
            state["source"] = source
            ui.clear(tabs)
            ui.add(tabs, ui.button("جدول", lambda: show(False), icon_name="menu", style="flat" if source else "primary", name="table-grid"))
            ui.add(tabs, ui.button("مصدر Typst", lambda: show(True), icon_name="code", style="primary" if source else "flat", name="table-code"))
            (show_source if source else show_grid)()
            show_lang()

        def save():
            if not apply_source():
                return
            text = serialize_table(spec)
            before = article.body
            after = append_table_to_body(before, text) if number is None else replace_table_in_body(before, spec, text)

            def do():
                article.body = after
                self.toggle_article(article, True)

            def undo():
                if article.body != after:  # the text was edited since: going back would lose that
                    self.notify("لا يمكن التراجع عن الجدول: عُدّل نص الموضوع بعده.", "warning")
                    return
                article.body = before
                self.toggle_article(article, True)

            self.close_dialog(card)
            self.record("إضافة جدول" if number is None else "تعديل جدول", do, undo)
            self.notify("تم إضافة الجدول." if number is None else "تم تحديث الجدول.", "positive")

        card = self.dialog(
            "محرر الجدول" if number is None else f"تعديل الجدول {number + 1}",
            tabs, lang_row, holder,
            self.buttons_row(ui.button("إلغاء", lambda: self.close_dialog(card), style="flat"),
                             ui.button("حفظ", save, style="primary", name="table-save")),
            width=width - 48, height=height - 60,
        )
        show(False)

    # --- spell check ---------------------------------------------------------

    def check_all(self) -> None:
        if not self.meeting.articles:
            self.notify("لا توجد مواضيع للفحص.", "warning", 2)
            return
        articles = list(self.meeting.articles)
        self.notify(f"جارٍ فحص {len(articles)} موضوعاً...", "info")

        def work():
            spell = _spell()
            if not spell.is_available():
                ui.post(self.no_dictionary)
                return
            ignored = load_personal_dict()
            counts = [(a, len(spell.check_text(a.body or "", ignored))) for a in articles]
            ui.post(lambda: done(counts))

        def done(counts):
            for article, count in counts:
                self.check_status[id(article)] = count
            clean = sum(1 for _a, count in counts if count == 0)
            self.spell_all_status = "clean" if clean == len(counts) else "errors"
            self.build_articles()
            if clean == len(counts):
                self.notify(f"اكتمل الفحص: {len(counts)} موضوعاً، لا توجد أخطاء.", "positive")
            else:
                self.notify(f"اكتمل الفحص: {clean}/{len(counts)} نظيف.", "warning", 5)

        threading.Thread(target=work, daemon=True).start()

    def no_dictionary(self) -> None:
        self.notify("المدقق الإملائي غير متوفر (مكتبة Hunspell أو القاموس).", "negative", 8)

    def spell_check(self, article: Article) -> None:
        ignored: set[str] = set()
        personal = load_personal_dict()
        state = {"issues": [], "loading": True, "word": None}
        suggestions: dict[str, list[str]] = {}
        box = ui.vbox(spacing=6)

        def render():
            if not r.Rwidget_is_valid(box):
                return
            ui.clear(box)
            if state["loading"]:
                ui.add(box, ui.label("جارٍ الفحص..."))
                return
            issues = state["issues"]
            if not issues:
                ui.add(box, ui.label("لا توجد أخطاء إملائية.", role=r.R_COLOR_SUCCESS, name="spell-clean"))
                return
            ui.add(box, self.muted(f"عدد المشاكل: {len(issues)}"))
            for number, issue in enumerate(issues[:100]):
                found = r.Rwidget_create(r.R_WIDGET_WRAP_BOX)
                r.Rslot_set_fill(found, 1.0)
                if issue.word in suggestions:
                    for choice, suggestion in enumerate(suggestions[issue.word]):
                        ui.add(found, ui.button(suggestion, lambda s=suggestion, i=issue: apply(s, i), style="flat",
                                                name=f"suggestion-{choice}"))
                    if not suggestions[issue.word]:
                        ui.add(found, self.muted("لا توجد اقتراحات"))
                elif state["word"] == issue.word:
                    ui.add(found, self.muted("جارٍ البحث..."))
                else:
                    ui.add(found, ui.button("اقتراحات", lambda i=issue: suggest(i), icon_name="search", style="flat", name=f"suggest-{number}"))
                ui.add(box, ui.hbox(
                    ui.label(issue.word, bold=True, bold_font=self.bold, width=130),
                    found,
                    ui.button("", lambda w=issue.word: add_word(w), icon_name="add", style="flat", tooltip="إضافة للقاموس الخاص"),
                    ui.button("تجاهل", lambda w=issue.word: ignore(w), style="flat"),
                ))

        def run():
            state["loading"] = True
            render()
            body, skip = article.body or "", ignored | personal

            def work():
                spell = _spell()
                if not spell.is_available():
                    ui.post(self.no_dictionary)
                    return
                issues = spell.check_text(body, skip)
                ui.post(lambda: finished(issues))

            threading.Thread(target=work, daemon=True).start()

        def finished(issues):
            state.update(issues=issues, loading=False)
            self.check_status[id(article)] = len(issues)
            render()

        def suggest(issue):
            state["word"] = issue.word
            render()

            def work():
                found = _spell().get_suggestions(issue.word, 5)
                ui.post(lambda: got(found))

            def got(found):
                suggestions[issue.word] = found
                state["word"] = None
                render()

            threading.Thread(target=work, daemon=True).start()

        def drop(words_gone):
            state["issues"] = words_gone
            self.check_status[id(article)] = len(words_gone)
            render()

        def apply(suggestion, issue):
            body = article.body or ""
            if not (0 <= issue.start <= len(body) and body[issue.start:issue.end] == issue.word):
                self.notify("تغيّر النص. أعد الفحص.", "warning")
                return
            delta = len(suggestion) - len(issue.word)
            article.body = body[: issue.start] + suggestion + body[issue.end:]
            for other in state["issues"]:
                if other.start > issue.start:
                    other.start += delta
                    other.end += delta
            drop([i for i in state["issues"] if i is not issue])

        def ignore(word):
            ignored.add(word)
            r.Rspell_ignore(word)
            drop([i for i in state["issues"] if i.word != word])

        def add_word(word):
            personal.add(word)
            add_to_personal_dict(word)
            r.Rspell_learn(word, None)
            drop([i for i in state["issues"] if i.word != word])
            self.notify(f"أُضيف للقاموس: {word}", "positive", 2)

        card = self.dialog(
            "التدقيق الإملائي",
            ui.scroll(box, fill=1),
            self.buttons_row(ui.button("إعادة الفحص", run, icon_name="refresh", style="flat"),
                             ui.button("إغلاق", lambda: self.close_dialog(card), style="primary")),
            width=640, height=min(520, self.window_size()[1] - 60),
            # the list shows the new colors and the corrected text
            on_closed=self.build_articles,
        )
        run()

    # --- templates -----------------------------------------------------------

    def known_committees(self) -> list[str]:
        names: set[str] = set()
        for path in load_recent_meetings():
            parts = list(Path(path).parts)
            if parts and parts[-1] == logic._MEETING_SUBDIR:
                parts.pop()
            if len(parts) >= 3 and parts[-3].strip():
                names.add(parts[-3].strip())
        names.update(t.get("committee", "").strip() for t in load_article_templates())
        names.discard("")
        return sorted(names)

    def known_targets(self) -> list[str]:
        names = set(load_known_targets())
        names.update((t.get("target") or "").strip() for t in load_article_templates())
        names.update((a.target or "").strip() for a in self.meeting.articles)
        names.discard("")
        return sorted(names)

    def templates_menu(self, anchor: int) -> None:
        current = (self.meeting.name or "").strip()
        templates = [t for t in load_article_templates() if (t.get("committee") or "").strip() == current]
        entries = [
            (t.get("name", ""), "file", lambda x=t: self.apply_article_template(x),
             lambda x=t: remove_article_template(x.get("name", ""), x.get("committee", "")))
            for t in templates
        ]
        self.menu(anchor, entries or [("لا توجد قوالب لهذا المجلس بعد.", None, None)], width=300)

    def apply_article_template(self, template: dict) -> None:
        article = Article()
        article.legal_refs = template.get("legal_refs", "") or ""
        article.target = template.get("target", "") or "المجلس العلمي"

        def do():
            self.meeting.articles.append(article)
            self.refresh_articles()

        def undo():
            del self.meeting.articles[_position(self.meeting.articles, article)]
            self.refresh_articles()

        self.record("إضافة موضوع من قالب", do, undo)
        self.notify(f"أُضيف موضوع من القالب: {template.get('name', '')}", "positive", 3)

    def ask_name(self, heading: str, note: str, suggested: str, on_name, existing=()) -> None:
        warning = ui.label("", role=r.R_COLOR_WARNING, size=13)

        def check(text):
            r.Rlabel_set_text(warning, "سيُستبدل القالب القائم بهذا الاسم." if text.strip() in existing else "")

        def save(*_):
            name = r.Rtext_input_get_text(field).strip()
            if not name:
                self.notify("الرجاء إدخال اسم.", "negative")
                return
            self.close_dialog(card)
            on_name(name)

        field = ui.text_input(suggested, check, on_commit=save, name="template-name")
        card = self.dialog(
            heading, self.muted(note), field, warning,
            self.buttons_row(ui.button("إلغاء", lambda: self.close_dialog(card), style="flat"),
                             ui.button("حفظ", save, style="primary", name="template-save")),
        )
        check(suggested)

    def save_article_template(self, article: Article) -> None:
        committee = (self.meeting.name or "").strip()

        def save(name):
            add_article_template(name=name, committee=committee, legal_refs=article.legal_refs or "",
                                 target=article.target or "")
            self.notify(f"حُفظ القالب: {name}", "positive", 3)

        self.ask_name(
            "حفظ كقالب",
            f"المجلس: {committee or '(غير محدد)'}\nسيُحفظ المستند والجهة فقط. "
            "العنوان والوصف والقرار يبقون فارغين لتعبئتهم لكل اجتماع.",
            (article.title or "").strip()[:60], save,
        )

    def save_meeting_template(self) -> None:
        m = self.meeting
        default = " ".join(s for s in (m.name.strip(), m.academic_year.strip()) if s) or "قالب جديد"

        def save(name):
            add_meeting_template(
                name, committee=m.name, academic_year=m.academic_year, approval_text=m.approval_text,
                time_digital=m.time_digital,
                members=[{"name": x.name, "role": x.role, "attendance": x.attendance, "excuse": x.excuse} for x in m.members],
            )
            self.notify(f"حُفظ القالب: {name}", "positive")

        self.ask_name(
            "حفظ كقالب اجتماع",
            "يُحفظ اسم المجلس، السنة، الأعضاء، صيغة الاعتماد، والوقت. لا يُحفظ رقم الجلسة، التاريخ، أو المواضيع.",
            default, save, {t.get("name") for t in load_meeting_templates()},
        )

    # --- approval ------------------------------------------------------------

    def build_end(self) -> None:
        page = self.page_boxes[END]
        ui.clear(page)
        m = self.meeting
        chars = max(40, (self.window_size()[0] - 80) // 8)
        field = lambda attr, rows: ui.editor(getattr(m, attr), lambda t: setattr(m, attr, t), min_rows=rows,
                                             chars_per_row=chars, name=attr)
        ui.add(page, self.title("الاعتماد"))
        ui.add(page, ui.label("نص التوصية"))
        ui.add(page, field("approval_text", 2))
        ui.add(page, self.title("جدول التوقيعات"))
        ui.add(page, self.muted("يُبنى تلقائياً من قائمة الأعضاء في تبويب «معلومات الاجتماع»."))
        if not m.members:
            ui.add(page, self.muted("لا يوجد أعضاء."))
        else:
            table = ui.grid()
            heading = lambda text: ui.label(text, bold=True, bold_font=self.bold)
            for column, text in enumerate(("م", "الاسم", "التوقيع")):
                ui.cell(table, heading(text), column, 0)
            for index, member in enumerate(m.members):
                ui.cell(table, ui.label(str(index + 1), width=28), 0, index + 1)
                ui.cell(table, ui.label(member.name or "(بدون اسم)", name=f"sign-{index}"), 1, index + 1)
            r.Rgrid_set_column_fill(table, 1, 1.0)
            r.Rgrid_set_column_fill(table, 2, 1.0)
            ui.add(page, ui.border(table, padding=10, outline=ui.color(r.R_COLOR_SEPARATOR)))
        ui.add(page, self.title("المدعوين"))
        ui.add(page, field("invitees", 3))
        ui.add(page, self.title("الإضافات والملحوظات"))
        ui.add(page, field("closing_notes", 4))

    # --- meetings: new, open, save -------------------------------------------

    def replace_meeting(self, loaded: Meeting, path: Path | None) -> None:
        self.undo_stack.clear()
        self.redo_stack.clear()
        for attr in _MEETING_FIELDS:
            setattr(self.meeting, attr, getattr(loaded, attr))
        self.meeting.members = list(loaded.members)
        self.meeting.articles = list(loaded.articles)
        self.loaded_path = path
        self.check_status.clear()
        self.spell_all_status = None
        self.expanded.clear()
        self.drop_preview()

    def reset_blank(self) -> None:
        self.replace_meeting(Meeting(), None)
        self.refresh_all()
        self.switch_tab(FRONT)
        self.mark_clean()
        self.notify("اجتماع جديد.", "positive", 3)

    def new_meeting(self) -> None:
        templates = load_meeting_templates()
        dirty = self.is_dirty()
        if not templates and not dirty:
            self.reset_blank()
            return
        rows = ui.vbox(spacing=6)

        def blank():
            self.close_dialog(card)
            self.reset_blank()

        def start(template):
            self.close_dialog(card)
            self.apply_meeting_template(template)

        def forget(template):
            remove_meeting_template(template.get("name", ""))
            self.close_dialog(card)
            self.new_meeting()

        if dirty:
            ui.add(rows, ui.label("يوجد اجتماع مفتوح بتغييرات غير محفوظة. سيُستبدل بالاجتماع الجديد.",
                                  role=r.R_COLOR_WARNING, wrap=True))
        ui.add(rows, ui.button("اجتماع فارغ", blank, icon_name="file", style="primary", name="new-blank"))
        if templates:
            ui.add(rows, self.muted("ابدأ من قالب"))
        for template in templates:
            ui.add(rows, ui.hbox(
                ui.button(template.get("name") or "(بدون اسم)", lambda t=template: start(t), icon_name="copy", style="flat", fill=1),
                ui.button("", lambda t=template: forget(t), icon_name="delete", style="flat", tooltip="حذف القالب"),
            ))
        card = self.dialog("إنشاء اجتماع جديد", rows,
                           self.buttons_row(ui.button("إلغاء", lambda: self.close_dialog(card), style="flat")))

    def apply_meeting_template(self, template: dict) -> None:
        meeting = Meeting()
        meeting.name = (template.get("committee") or "").strip()
        meeting.academic_year = (template.get("academic_year") or "").strip()
        meeting.approval_text = (template.get("approval_text") or "").strip() or meeting.approval_text
        meeting.time_digital = (template.get("time_digital") or "").strip()
        logic._sync_time_phrase(meeting)
        meeting.members = [
            Member(
                name=(x.get("name") or "").strip(),
                role=(x.get("role") or "").strip() or "عضواً",
                attendance=(x.get("attendance") or "").strip() or "حاضر",
                excuse=(x.get("excuse") or "").strip() or "-",
            )
            for x in template.get("members") or []
            if isinstance(x, dict)
        ]
        self.replace_meeting(meeting, None)
        self.refresh_all()
        self.switch_tab(FRONT)
        self.mark_clean()
        self.notify(f"اجتماع جديد من القالب: {template.get('name', '')}", "positive")

    def open_after_asking(self, source: Path) -> None:
        """Opens a meeting; if the one open has changes not saved, asks first: they would be lost."""
        if not self.is_dirty():
            self.open_meeting_at(source)
            return
        self.confirm("تغييرات غير محفوظة", "يوجد اجتماع بتغييرات غير محفوظة. سيُستبدل بالاجتماع الذي ستفتحه. هل تريد المتابعة؟",
                     "فتح دون حفظ", lambda: self.open_meeting_at(source))

    def open_meeting_at(self, source: Path) -> bool:
        resolved = logic._resolve_meeting_dir(source)
        if resolved is None:
            remove_recent_meeting(source)
            self.notify(f"المجلد المختار لا يحتوي على اجتماع: {source}", "negative")
            return False
        try:
            loaded = read_meeting(resolved)
        except (OSError, UnicodeDecodeError) as exc:
            self.notify(f"تعذّر فتح الاجتماع: {exc}", "negative")
            return False
        loaded.number_num = logic._normalize_meeting_number(loaded.number_num)
        self.replace_meeting(loaded, resolved)
        add_recent_meeting(resolved)
        add_known_targets([a.target for a in self.meeting.articles if a.target])
        self.refresh_all()
        self._build_tabs()
        self.mark_clean()
        self.notify(f"فُتح: {logic._meeting_label_for_path(resolved)}", "positive")
        return True

    def choose_folder(self, start: Path) -> Path | None:
        desc = r.RFileDialogDesc()
        desc.parent = self.window
        directory = str(start if start.exists() else Path.home()).encode()
        desc.directory = directory
        chosen = r.Rfile_dialog_select_folder(desc)
        return Path(chosen) if chosen else None

    def open_meeting(self) -> None:
        source = self.choose_folder(load_meetings_root())
        if source is not None:
            self.open_after_asking(source)

    def destination(self) -> Path | None:
        m = self.meeting
        problems = self.blocking_problems()
        if problems:
            self.refuse_save(problems)
            return None
        name, year, number = (m.name or "").strip(), (m.academic_year or "").strip(), (m.number_num or "").strip()
        clean = logic._sanitize_path_component
        return load_meetings_root() / clean(name) / clean(year) / clean(number) / logic._MEETING_SUBDIR

    def save(self, then=None) -> None:
        """Writes the meeting; then(folder) runs once it is written (after a confirmation, if one is needed)."""
        self.meeting.number_num = logic._normalize_meeting_number(self.meeting.number_num)
        destination = self.destination()
        if destination is None:
            return
        loaded = self.loaded_path
        # a meeting opened from its own folder is saved there, wherever that is
        if loaded is not None and loaded.name == logic._MEETING_SUBDIR:
            destination = loaded
        legacy = None
        if (loaded is not None and loaded.name != logic._MEETING_SUBDIR and logic._is_meeting_dir(loaded)
                and destination.parent == loaded):
            legacy = loaded
        if loaded != destination and legacy is None and logic._is_meeting_dir(destination):
            self.confirm(
                "اجتماع بنفس الرقم موجود",
                f"يوجد اجتماع محفوظ بنفس المجلس والسنة والرقم. الحفظ سيستبدل بياناته. هل تريد المتابعة؟\n{destination}",
                "استبدال", lambda: self.write(destination, legacy, then),
            )
            return
        self.write(destination, legacy, then)

    def write(self, destination: Path, legacy: Path | None, then) -> None:
        try:
            write_meeting(self.meeting, destination)
        except OSError as exc:
            self.notify(f"تعذّر الحفظ: {exc}", "negative")
            return
        if legacy is not None:
            # only the files of the meeting: photos and notes beside them stay
            import shutil

            (legacy / "main.typ").unlink(missing_ok=True)
            for folder in ("lib", "articles"):
                shutil.rmtree(legacy / folder, ignore_errors=True)
        self.loaded_path = destination
        add_recent_meeting(destination)
        add_known_targets([a.target for a in self.meeting.articles if a.target])
        self.mark_clean()
        self._build_header()
        self.notify(f"حُفظ في: {logic._meeting_label_for_path(destination)}", "positive", 5)
        if then is not None:
            then(destination)

    def open_folder(self) -> None:
        if self.loaded_path is not None and self.loaded_path.exists():
            self.open_external(self.loaded_path)
            return
        self.notify("لم يُحفظ الاجتماع بعد.", "negative")

    # --- PDF -----------------------------------------------------------------

    def compile(self) -> None:
        self.save(then=self.start_compile)

    def start_compile(self, folder: Path) -> None:
        typst = find_typst()
        if typst is None:
            self.notify("لم يتم العثور على برنامج typst. الرجاء تثبيته.", "negative")
            return
        if self.compiling:
            return
        self.compiling = True
        self.notify("جارٍ التصدير...", "info", 3)
        before_export = self.active_tab
        self.show_export_skeleton()  # the shape of the pages, shimmering, until the file is there
        self.switch_tab(PDF)
        pdf = folder / "main.pdf"
        preview = folder / "_preview"
        use_view = bool(r.Rpdf_is_available())  # PDFium shows the PDF itself; else pictures of its pages

        def work():
            try:
                preview.mkdir(exist_ok=True)
                for old in [*preview.glob("page-*.png"), *preview.glob("page-*.svg")]:
                    old.unlink()
                base = [str(typst), "compile", *_font_args()]
                run = lambda *more: subprocess.run([*base, *more], capture_output=True, encoding="utf-8",
                                                   errors="replace", timeout=60, **logic._subprocess_kwargs())
                result = run(str(folder / "main.typ"), str(pdf))
                if result.returncode != 0:
                    error = (result.stderr or result.stdout).strip()[:400] or "خطأ غير معروف"
                    ui.post(lambda: failed(f"فشل التصدير: {error}"))
                    return
                pages = []
                if not use_view:
                    run(str(folder / "main.typ"), str(preview / "page-{0p}.png"), "--ppi", str(PREVIEW_PPI))
                    pages = sorted(preview.glob("page-*.png"))
                ui.post(lambda: done(pages))
            except (OSError, subprocess.TimeoutExpired) as exc:
                message = f"تعذّر التصدير: {exc}"
                ui.post(lambda: failed(message))

        def failed(message):
            self.compiling = False
            self.build_preview()  # what was there before, in the place of the placeholder
            self.switch_tab(before_export)
            self.notify(message, "negative", 10)

        def done(pages):
            self.compiling = False
            if self.loaded_path != folder:
                self.build_preview()
                return  # another meeting was opened meanwhile
            self.pages, self.pdf_path = pages, pdf
            self.build_preview()
            self.switch_tab(PDF)
            self.notify(f"تم التصدير: {logic._meeting_label_for_path(folder)}", "positive", 5)

        threading.Thread(target=work, daemon=True).start()

    def drop_preview(self) -> None:
        self.pages, self.pdf_path, self.page_total = [], None, 0

    def has_pdf(self) -> bool:
        return self.pdf_path is not None and self.pdf_path.exists()

    def build_preview(self) -> None:
        page = self.page_boxes[PDF]
        ui.clear(page)
        for texture in self.textures:
            r.Rtexture_destroy(texture)
        self.textures = []
        if not (self.pages or self.has_pdf()):
            ui.add(page, self.muted("اضغط زر التصدير لإنشاء الملف وعرضه هنا."))
            return
        if self.has_pdf():
            ui.add(page, ui.hbox(
                ui.button("فتح PDF", lambda: self.open_external(self.pdf_path), icon_name="external-link", name="open-pdf"),
                ui.button("طباعة التواقيع", self.print_last_page, icon_name="edit", tooltip="طباعة آخر صفحة فقط"),
                ui.button("طباعة الكل", lambda: self.print_pdf(self.pdf_path), icon_name="print"),
                halign=r.R_HALIGN_CENTER,
            ))
        if not self.pages and self.has_pdf():
            self.show_pdf_view(page)
            return
        width = min(760, self.window_size()[0] - 60)
        holder = ui.vbox(spacing=12)
        ui.add(page, ui.scroll(holder, fill=1))
        for path in self.pages:
            texture = r.Rtexture_create_from_file(str(path))
            if texture == r.R_INVALID_ID:
                continue
            self.textures.append(texture)
            pixels_w, pixels_h = r.Rtexture_get_size(texture)
            image = r.Rwidget_create(r.R_WIDGET_IMAGE)
            r.Rimage_set_texture(image, texture)
            r.Rimage_set_stretch(image, r.R_STRETCH_FIT)
            r.Rwidget_set_size(image, float(width), float(width * pixels_h / max(1, pixels_w)))
            r.Rslot_set_halign(image, r.R_HALIGN_CENTER)
            ui.add(holder, image)

    def _watch_size(self) -> None:
        size = tuple(self.window_size())
        if size != self.watched_size:
            self.watched_size = size
            ui.later(0.25, ui.fit_editors)  # the fields have another width: their height follows
            if self.dialogs:
                self.resize_dialogs(*size)

    def resize_dialogs(self, width: int, height: int) -> None:
        """The dialogs follow the window: none wider than it, and one that filled it still does."""
        for card in list(self.dialogs):
            spec = self.dialog_sizes.get(card)
            if spec is None or not r.Rwidget_is_valid(card):
                continue
            if spec["wide"]:
                new_width = float(max(280, width - spec["margin_w"]))
            else:
                new_width = float(max(280, min(spec["width"], width - 48)))
            if spec["height"] <= 0:
                new_height = -1.0
            elif spec["tall"]:
                new_height = float(max(240, height - spec["margin"]))
            else:
                new_height = float(max(200, min(spec["height"], height - 60)))
            r.Rwidget_set_size(card, new_width, new_height)

    def _on_resize(self, window, width, height, user=None) -> None:
        """The PDF is drawn again at every width while the window is dragged, which is slow: the viewer
        is put away while the size changes, and the placeholder takes its place, as wide as the window;
        the viewer is back once the size has been still for a moment."""
        self.watched_size = (width, height)
        ui.later(0.25, ui.fit_editors)
        self.resize_dialogs(width, height)
        view = getattr(self, "pdf_view", None)
        if view is None or not r.Rwidget_is_valid(view) or self.active_tab != PDF:
            return
        if r.Rwidget_get_visibility(view) != r.R_COLLAPSED:
            r.Rwidget_set_visibility(view, r.R_COLLAPSED)
        now = time.monotonic()
        if now - getattr(self, "skeleton_at", 0.0) > 0.05:  # (made again for the new width, not at every pixel)
            self.skeleton_at = now
            self.drop_resize_skeleton()
            holder = ui.vbox(*self.skeleton_items(), spacing=12, fill=1)
            self.resize_skeleton = holder
            ui.add(self.page_boxes[PDF], holder)
        if self.resize_timer is not None:
            r.Rtimer_destroy(self.resize_timer)
        self.resize_timer = r.Rtimer_create(0.25, False, self._resize_done_cb)

    def drop_resize_skeleton(self) -> None:
        holder = getattr(self, "resize_skeleton", None)
        if holder is not None and r.Rwidget_is_valid(holder):
            r.Rwidget_destroy(holder)
        self.resize_skeleton = None

    def _resize_done(self) -> None:
        self.resize_timer = None
        self.drop_resize_skeleton()
        view = getattr(self, "pdf_view", None)
        if view is not None and r.Rwidget_is_valid(view):
            r.Rwidget_set_visibility(view, r.R_VISIBLE)

    def show_pdf_view(self, page: int) -> None:
        """The exported PDF in Raven's own viewer (PDFium): vector pages, zoom, selection."""
        view = r.Rwidget_create(r.R_WIDGET_PDF_VIEW)
        r.Rpdf_view_set_fit(view, r.R_PDF_FIT_WIDTH)
        r.Rslot_set_fill(view, 1.0)
        if not r.Rpdf_view_load_file(view, str(self.pdf_path), None):
            self.notify(f"تعذّر عرض الملف: {r.Rpdf_view_get_status(view).name}", "negative")
        self.page_total = r.Rpdf_view_get_page_count(view)
        ui.add(page, view)
        self.pdf_view = view

    def skeleton_items(self) -> list[int]:
        """A page with the places of a heading, lines and a table, each one shimmering, as wide as the window lets it be."""
        dark = load_theme() == "dark"
        base = (0.22, 0.23, 0.26, 1.0) if dark else (0.88, 0.89, 0.91, 1.0)
        light = (0.34, 0.35, 0.39, 1.0) if dark else (0.97, 0.97, 0.98, 1.0)
        shimmer = r.Reffect_get(r.R_EFFECT_SHIMMER)

        def block(width, height, **kw):
            look = r.RShaderLook()
            r.Rshader_look_init(look)
            r.Reffect_get_defaults(r.R_EFFECT_SHIMMER, look)
            look.color[:] = base
            look.color2[:] = light
            look.radius = 6.0
            holder = ui.border(ui.spacer(), padding=0, radius=6, width=width, height=height, **kw)
            r.Rborder_set_effect(holder, shimmer, look)
            return holder

        # The page grows and shrinks with the window, keeping the shape of an A4 sheet like the real pages.
        paper = max(240, self.window_size()[0] - 80)
        unit = paper / 620

        def tall(value):
            return value * unit

        lines = [block(paper * share, tall(12)) for share in (0.5, 0.95, 0.9, 0.97, 0.6)]
        sheet = ui.border(
            ui.vbox(
                ui.hbox(block(paper * 0.22, tall(54)), ui.spacer(), block(paper * 0.28, tall(54))),
                block(paper * 0.4, tall(18), halign=r.R_HALIGN_CENTER),
                ui.vbox(*[block(paper * 0.86, tall(16)) for _ in range(3)], spacing=tall(10)),
                block(paper * 0.86, tall(150)),
                ui.vbox(*lines, spacing=tall(10)),
                spacing=tall(26),
            ),
            padding=tall(26), radius=4, background=ui.color(r.R_COLOR_PANEL), outline=ui.color(r.R_COLOR_SEPARATOR),
            width=paper, height=paper * 1.414, name="export-skeleton", halign=r.R_HALIGN_CENTER,
        )
        return [self.muted("جارٍ إنشاء الملف…", halign=r.R_HALIGN_CENTER), sheet]

    def show_export_skeleton(self) -> None:
        """While the PDF is made: the placeholder in the place of the preview."""
        page = self.page_boxes[PDF]
        ui.clear(page)
        for texture in self.textures:
            r.Rtexture_destroy(texture)
        self.textures = []
        for item in self.skeleton_items():
            ui.add(page, item)

    def print_pdf(self, path: Path) -> None:
        if sys.platform == "win32":
            os.startfile(str(path), "print")  # noqa: S606
            return
        try:
            result = subprocess.run(["lp", str(path)], capture_output=True, text=True, timeout=10)
        except FileNotFoundError:
            self.notify("lp غير مثبت. سيُفتح PDF للطباعة يدوياً.", "warning")
            self.open_external(path)
            return
        except subprocess.TimeoutExpired:
            self.notify("انتهى وقت الطباعة.", "negative")
            return
        if result.returncode == 0:
            self.notify("أُرسلت إلى الطابعة.", "positive", 3)
            return
        self.notify(f"تعذّر الإرسال إلى الطابعة. سيُفتح PDF.\n{(result.stderr or result.stdout).strip()}", "warning", 6)
        self.open_external(path)

    def print_last_page(self) -> None:
        if not self.has_pdf() or not (self.pages or self.page_total):
            self.notify("لم يتم تصدير PDF بعد.", "negative")
            return
        typst = find_typst()
        main_typ = self.pdf_path.parent / "main.typ"
        last = self.pdf_path.parent / "_preview" / "last-page.pdf"
        try:
            result = subprocess.run(
                [str(typst), "compile", *_font_args(), "--pages", str(len(self.pages) or self.page_total), str(main_typ), str(last)],
                capture_output=True, encoding="utf-8", errors="replace", timeout=30, **logic._subprocess_kwargs(),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.notify(f"تعذّر تجهيز صفحة التواقيع: {exc}", "negative")
            return
        if result.returncode != 0:
            self.notify(f"تعذّر تجهيز صفحة التواقيع: {result.stderr.strip()[:300]}", "negative")
            return
        self.print_pdf(last)

    def open_external(self, path: Path) -> None:
        try:
            if sys.platform == "win32":
                os.startfile(str(path))  # noqa: S606
            else:
                # the libraries of this app's shell are not for the programs it starts
                environment = {k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"}
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)], env=environment)
        except OSError as exc:
            self.notify(f"تعذّر الفتح: {exc}", "negative")

    # --- lists with a search field: palette, recent meetings -----------------

    def picker(self, heading: str, placeholder: str, entries, footer=()) -> None:
        """entries: (label, hint, action, remove or None)."""
        state = {"selected": 0, "filtered": list(entries), "query": ""}
        rows = ui.vbox(spacing=2)

        def render():
            ui.clear(rows)
            if not state["filtered"]:
                ui.add(rows, self.muted("لا توجد نتائج", pad=8))
            for index, (text, hint, action, remove) in enumerate(state["filtered"]):
                row = ui.hbox(ui.button(text, lambda i=index: accept(i), style="primary" if index == state["selected"] else "flat",
                                        fill=1, name=f"pick-{index}"), spacing=6)
                if hint:
                    ui.add(row, self.muted(hint))
                if remove is not None:
                    ui.add(row, ui.button("", lambda e=state["filtered"][index]: forget(e), icon_name="close", style="flat", tooltip="إزالة من القائمة"))
                ui.add(rows, row)
                if index == state["selected"]:
                    r.Rwidget_scroll_into_view(row)

        def refilter(text):
            query = text.strip().lower()
            state["filtered"] = [e for e in entries if not query or query in e[0].lower()]
            state["selected"] = 0
            render()

        def accept(index=None):
            index = state["selected"] if index is None else index
            if 0 <= index < len(state["filtered"]):
                self.close_dialog(card)
                state["filtered"][index][2]()

        def forget(entry):
            entry[3]()
            entries.remove(entry)
            state["filtered"].remove(entry)
            state["selected"] = 0
            render()

        def keys(event):
            if event.type == r.R_EVENT_KEY_DOWN and event.key in (r.R_KEY_UP, r.R_KEY_DOWN) and state["filtered"]:
                step = -1 if event.key == r.R_KEY_UP else 1
                state["selected"] = (state["selected"] + step) % len(state["filtered"])
                render()
                return True
            return False

        field = ui.text_input("", refilter, placeholder=placeholder, on_commit=lambda _t: accept(), name="picker-search")
        ui.on_event(field, keys)
        card = self.dialog(
            heading, field, ui.scroll(rows, fill=1),
            self.buttons_row(*[ui.button(t, lambda a=a: (self.close_dialog(card), a()), style="flat") for t, a in footer],
                             ui.button("إغلاق", lambda: self.close_dialog(card), style="primary")),
            width=520, height=min(480, self.window_size()[1] - 60),
        )
        render()
        r.Rwidget_focus(field)

    def open_recent(self) -> None:
        recents = load_recent_meetings()
        for path in [p for p in recents if not logic._is_meeting_dir(p)]:
            remove_recent_meeting(path)
        entries = [
            (logic._meeting_label_for_path(p), "", lambda x=p: self.open_after_asking(x), lambda x=p: remove_recent_meeting(x))
            for p in load_recent_meetings()
        ]
        self.picker("الاجتماعات الأخيرة", "ابحث في الاجتماعات الأخيرة...", entries,
                    footer=[("نسيان كل الاجتماعات", clear_recent_meetings)] if entries else [])

    def commands(self):
        """(label, shortcut text, key, shift, action, active)"""
        theme = "الوضع الفاتح" if load_theme() == "dark" else "الوضع الداكن"
        has_pdf = self.has_pdf()
        return [
            ("موضوع جديد", "Ctrl+N", r.R_KEY_N, False, self.add_article, True),
            ("اجتماع جديد", "Ctrl+Shift+N", r.R_KEY_N, True, self.new_meeting, True),
            ("حفظ", "Ctrl+S", r.R_KEY_S, False, self.save, True),
            ("تراجع", "Ctrl+Z", r.R_KEY_Z, False, self.undo, bool(self.undo_stack)),
            ("إعادة", "Ctrl+Shift+Z", r.R_KEY_Z, True, self.redo, bool(self.redo_stack)),
            ("فتح", "Ctrl+O", r.R_KEY_O, False, self.open_meeting, True),
            ("الاجتماعات الأخيرة", "Ctrl+R", r.R_KEY_R, False, self.open_recent, bool(load_recent_meetings())),
            ("فتح مجلد الاجتماع", "Ctrl+Shift+F", r.R_KEY_F, True, self.open_folder, True),
            ("بحث في الاجتماعات", "Ctrl+F", r.R_KEY_F, False, self.open_search, True),
            ("تصفية مواضيع هذا الاجتماع", "/", None, False, self.open_filter, True),
            ("التدقيق الإملائي لكل المواضيع", "Ctrl+P", r.R_KEY_P, False, self.check_all, bool(self.meeting.articles)),
            ("تصدير PDF", "Ctrl+E", r.R_KEY_E, False, self.compile, True),
            ("بيانات الاجتماع", "Ctrl+1", r.R_KEY_1, False, lambda: self.switch_tab(FRONT), True),
            ("المواضيع", "Ctrl+2", r.R_KEY_2, False, lambda: self.switch_tab(ARTICLES), True),
            ("الاعتماد", "Ctrl+3", r.R_KEY_3, False, lambda: self.switch_tab(END), True),
            ("معاينة PDF", "Ctrl+4", r.R_KEY_4, False, lambda: self.switch_tab(PDF), True),
            (theme, "", None, False, self.toggle_theme, True),
            ("الإعدادات", "", None, False, self.open_settings, True),
            ("حول التطبيق", "", None, False, self.open_about, True),
            ("اختصارات لوحة المفاتيح", "", None, False, self.show_shortcuts, True),
            ("فتح PDF في القارئ الافتراضي", "", None, False, lambda: self.open_external(self.pdf_path), has_pdf),
            ("طباعة الكل", "", None, False, lambda: self.print_pdf(self.pdf_path), has_pdf),
            ("طباعة آخر صفحة", "", None, False, self.print_last_page, has_pdf),
        ]

    def is_typing(self) -> bool:
        """The focus is in a field where a / is text."""
        focused = r.Rwindow_get_focused_widget(self.window)
        if focused == r.R_INVALID_ID:
            return False
        return r.Rwidget_get_type(focused) in (r.R_WIDGET_TEXT_INPUT, r.R_WIDGET_TEXT_EDITOR, r.R_WIDGET_COMBO_BOX, r.R_WIDGET_SPIN_BOX)

    def command_palette(self) -> None:
        entries = [(text, shortcut, action, None) for text, shortcut, _k, _s, action, active in self.commands() if active]
        self.picker("لوحة الأوامر", "ابحث عن أمر...", entries)

    def _on_window_event(self, window, event, user) -> int:
        e = event.contents
        self.watch_drag(e)
        if self.column_drag is not None and e.type in (r.R_EVENT_MOUSE_MOVE, r.R_EVENT_MOUSE_UP):
            drag = self.column_drag
            if e.type == r.R_EVENT_MOUSE_MOVE:
                # the table is right to left: the handle of a column is on its left edge, and going left widens;
                # the handle of a row is under it, and going down makes it taller
                delta = drag["sign"] * (e.x - drag["start"]) if drag["axis"] == "x" else (e.y - drag["start"])
                drag["set"](drag["size"] + delta)
            else:
                self.column_drag = None
                ui.post(drag["done"])
            return 1
        if e.type == r.R_EVENT_KEY_DOWN and e.key == r.R_KEY_SLASH and not e.modifiers and not self.dialogs and not self.is_typing():
            self.slash_at = time.time()  # the / may still arrive as text, in the field this opens
            ui.post(self.open_filter)
            return 1
        if e.type == r.R_EVENT_KEY_DOWN and e.key == r.R_KEY_ESCAPE and not e.modifiers and not self.dialogs and self.filter_open:
            focused = r.Rwindow_get_focused_widget(self.window)
            if focused == r.Rwidget_find(self.window, "filter-field") or not self.is_typing():
                ui.post(self.toggle_filter)
                return 1
        if e.type != r.R_EVENT_KEY_DOWN or not e.modifiers & r.R_MOD_CTRL or self.dialogs:
            return 0
        shift = bool(e.modifiers & r.R_MOD_SHIFT)
        if e.key == r.R_KEY_Z and self.is_typing():
            return 0  # the field has its own undo
        # run after the event: an action may rebuild what has the focus
        if e.key == r.R_KEY_P and shift:
            ui.post(self.command_palette)
            return 1
        if e.key in (r.R_KEY_UP, r.R_KEY_DOWN) and not shift:
            return int(self.move_focused_article(-1 if e.key == r.R_KEY_UP else 1))
        for _text, _shortcut, key, wants_shift, action, active in self.commands():
            if key is not None and e.key == key and wants_shift == shift:
                if active:
                    ui.post(action)
                return 1
        return 0

    # --- search --------------------------------------------------------------

    def open_search(self) -> None:
        """Searches the topics of all the meetings: the results are grouped by meeting, with the matches in bold."""
        results = ui.vbox(spacing=6)
        summary = self.muted("")

        def open_meeting(path, index=None):
            self.close_dialog(card)
            # another meeting is loaded from disk (after asking, if the open one has unsaved edits)
            if str(path) != "." and path != self.loaded_path:
                if self.is_dirty():
                    self.confirm("تغييرات غير محفوظة", "يوجد اجتماع بتغييرات غير محفوظة. سيُستبدل بالاجتماع الذي ستفتحه. هل تريد المتابعة؟",
                                 "فتح دون حفظ", lambda: show(path, index, load=True))
                    return
                show(path, index, load=True)
                return
            show(path, index, load=False)

        def show(path, index, load):
            if load and not self.open_meeting_at(path):
                return
            if self.filter_open and self.filter_text:
                self.filter_text = ""
                self.build_articles()
            self.switch_tab(ARTICLES)
            if index is not None and index < len(self.meeting.articles):
                article = self.meeting.articles[index]
                self.toggle_article(article, True)
                ui.post(lambda: r.Rwidget_scroll_into_view(self.rows[id(article)]["card"]))

        def hit_row(hit, number):
            pieces = list(hit.pieces) or [(hit.snippet, False)]
            if len(pieces) > 9:
                pieces = pieces[:9] + [("…", False)]
            snippet = [self.muted(f"{hit.field_label}:\u00a0", size=13)]
            for text, match in pieces:
                # a space at the end of a piece would be dropped by its label: a fixed one is kept
                text = (("\u00a0" if text[:1] == " " else "") + text.strip() + ("\u00a0" if text[-1:] == " " else ""))
                snippet.append(ui.label(text, size=13, bold=match, bold_font=self.bold,
                                        role=r.R_COLOR_ACCENT if match else r.R_COLOR_TEXT_PLACEHOLDER))
            badge = ui.border(ui.label(str(hit.article_index + 1), bold=True, bold_font=self.bold, role=r.R_COLOR_ACCENT,
                                       halign=r.R_HALIGN_CENTER),
                              padding=(6, 2, 6, 2), radius=7, background=(*ui.color(r.R_COLOR_ACCENT)[:3], 0.16),
                              valign=r.R_VALIGN_TOP, width=34)
            title = ui.label(hit.article_title.replace("\n", " "), bold=True, bold_font=self.bold, wrap=True, fill=1)
            tag = [ui.label("مسحوب", size=13, role=r.R_COLOR_WARNING)] if hit.withdrawn else []
            shown = [] if hit.field_label == "العنوان" else [ui.hbox(*snippet, spacing=0)]  # a match in the title is the title above
            body = ui.vbox(ui.hbox(title, *tag, spacing=8), *shown, spacing=2, fill=1)
            row = ui.button("", lambda h=hit: open_meeting(h.meeting_path, h.article_index), style="flat", name=f"hit-{number}")
            ui.add(row, ui.hbox(badge, body, spacing=10))
            return row

        def render(hits, query=""):
            if not r.Rwidget_is_valid(results):
                return
            ui.clear(results)
            if hits is None:
                r.Rlabel_set_text(summary, "اكتب كلمات للبحث عن موضوع في كل الاجتماعات، ثم اضغط Enter.")
                return
            if not hits:
                r.Rlabel_set_text(summary, f"لا توجد نتائج لـ «{query}».")
                return
            meetings = {h.meeting_path for h in hits}
            shown = hits[:100]
            text = f"{len(hits)} نتيجة في {len(meetings)} اجتماع"
            if len(hits) > len(shown):
                text += f"  ·  تُعرض أول {len(shown)}: أضف كلمة لتضييق البحث"
            r.Rlabel_set_text(summary, text)
            current, count_label, counts = None, None, {}
            for h in shown:
                counts[h.meeting_path] = counts.get(h.meeting_path, 0) + 1
            for number, hit in enumerate(shown):
                if hit.meeting_path != current:
                    current = hit.meeting_path
                    ui.add(results, ui.border(
                        ui.hbox(ui.label(hit.meeting_label, bold=True, bold_font=self.bold),
                                self.muted(f"({counts[current]})"), ui.spacer(),
                                ui.button("فتح الاجتماع", lambda p=current: open_meeting(p), style="flat",
                                          icon_name="open", name=f"open-meeting-{number}"),
                                spacing=8),
                        padding=(10, 2, 6, 2), radius=8, background=ui.color(r.R_COLOR_PANEL)))
                ui.add(results, hit_row(hit, number))

        def run(*_):
            query = r.Rtext_input_get_text(field).strip()
            if not query:
                return
            r.Rlabel_set_text(summary, "جارٍ البحث…")
            root = load_meetings_root()
            threading.Thread(target=lambda: (lambda hits: ui.post(lambda: render(hits, query)))(logic._search_articles(root, query)),
                             daemon=True).start()

        field = ui.text_input("", placeholder="ابحث في عناوين ومحتوى المواضيع...", on_commit=run, fill=1, name="search-field")
        card = self.dialog(
            "بحث في الاجتماعات",
            ui.hbox(field, ui.button("بحث", run, icon_name="search", style="primary", name="search-run")),
            summary, ui.scroll(results, fill=1),
            self.buttons_row(ui.button("إغلاق", lambda: self.close_dialog(card), style="primary")),
            width=900, height=self.window_size()[1] - 80,
        )
        render(None)
        r.Rwidget_focus(field)

    # --- history, settings, about --------------------------------------------

    def show_history(self) -> None:
        rows = ui.vbox(spacing=6)
        roles = {"positive": r.R_COLOR_SUCCESS, "negative": r.R_COLOR_DANGER, "warning": r.R_COLOR_WARNING}
        if not self.history:
            ui.add(rows, self.muted("لا توجد إشعارات بعد."))
        for stamp, message, kind in reversed(self.history[-200:]):
            ui.add(rows, ui.hbox(self.muted(stamp, width=66), ui.label(message, role=roles.get(kind), wrap=True, fill=1)))
        card = self.dialog("سجل الإشعارات", ui.scroll(rows, fill=1),
                           self.buttons_row(ui.button("إغلاق", lambda: self.close_dialog(card), style="primary")),
                           width=640, height=min(460, self.window_size()[1] - 60))

    def toggle_theme(self) -> None:
        save_theme("light" if load_theme() == "dark" else "dark")
        self.restyle()

    def restyle(self) -> None:
        self._load_fonts()  # the font of the app may have changed
        self._apply_theme()
        # colors given to widgets are read when they are made: make them again
        tab = self.active_tab
        self._build()
        self.switch_tab(tab)

    def more_menu(self, anchor: int) -> None:
        dark = load_theme() == "dark"
        self.menu(anchor, [
            ("الوضع الفاتح" if dark else "الوضع الداكن", "sun" if dark else "moon", self.toggle_theme),
            ("الإعدادات", "settings", self.open_settings),
            ("حول التطبيق", "info", self.open_about),
        ])

    def open_settings(self) -> None:
        labels = list(FONT_LABELS.values())
        keys = {label: key for key, label in FONT_LABELS.items()}
        ui_font_labels = {key: spec[0] for key, spec in UI_FONTS.items()}
        ui_font_keys = {label: key for key, label in ui_font_labels.items()}
        looks = {"flat": "مسطّح", "glass": "زجاجي", "native": "حسب النظام"}
        look_keys = {text: key for key, text in looks.items()}
        state = {"font": load_font(), "title_font": load_title_font()}
        state["look"] = load_look()
        state["ui_font"] = load_ui_font()
        root = ui.text_input(str(load_meetings_root()), fill=1, name="settings-root")

        def browse():
            chosen = self.choose_folder(Path(r.Rtext_input_get_text(root) or str(Path.home())))
            if chosen is not None:
                r.Rtext_input_set_text(root, str(chosen))

        def font_row(key, size):
            size_field = ui.text_input(str(size), width=70)
            return size_field, ui.hbox(
                ui.combo(labels, FONT_LABELS[state[key]], lambda t, k=key: state.update({k: keys.get(t, state[k])}), fill=1),
                ui.label("الحجم"), size_field,
            )

        body_size, body_row = font_row("font", load_font_size())
        title_size, title_row = font_row("title_font", load_title_size())

        def clamp(widget, default):
            try:
                value = int(r.Rtext_input_get_text(widget))
            except ValueError:
                value = default
            return max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, value))

        def save():
            new_root = r.Rtext_input_get_text(root).strip()
            if not new_root:
                self.notify("الرجاء إدخال مسار صالح.", "negative")
                return
            save_meetings_root(new_root)
            save_font(state["font"])
            save_title_font(state["title_font"])
            save_font_size(clamp(body_size, DEFAULT_FONT_SIZE))
            save_title_size(clamp(title_size, DEFAULT_TITLE_SIZE))
            look_changed = state["look"] != load_look() or state["ui_font"] != load_ui_font()
            save_ui_font(state["ui_font"])
            save_look(state["look"])
            self.notify("تم حفظ الإعدادات.", "positive")
            self.close_dialog(card)
            if look_changed:
                ui.post(self.restyle)

        config = Path(self.info["config_path"])
        card = self.dialog(
            "الإعدادات",
            self.muted("مجلد الاجتماعات"),
            ui.hbox(root, ui.button("", browse, icon_name="open", style="flat", tooltip="تصفّح")),
            self.muted("الموقع الافتراضي لحفظ المحاضر الجديدة. لن تُنقل المحاضر الموجودة."),
            self.muted("المظهر"),
            ui.combo(list(looks.values()), looks[state["look"]], lambda t: state.update(look=look_keys.get(t, state["look"])), name="settings-look"),
            self.muted("مسطّح: بسيط وكثيف للعمل. زجاجي: أزرار وحقول شفافة مستديرة. حسب النظام: مظهر ويندوز أو ماك أو جنوم."),
            self.muted("خط الواجهة"),
            ui.combo(list(ui_font_labels.values()), ui_font_labels[state["ui_font"]], lambda t: state.update(ui_font=ui_font_keys.get(t, state["ui_font"])), name="settings-ui-font"),
            self.muted("خط النص"), body_row,
            self.muted("خط عناوين المواضيع"), title_row,
            self.muted("تُطبَّق الخطوط والأحجام عند حفظ المحضر التالي."),
            self.muted("ملف الإعدادات"),
            ui.hbox(
                ui.label(str(config), size=12, fill=1, wrap=True),
                ui.button("", self.config_editor, icon_name="edit", style="flat", tooltip="تحرير داخل التطبيق", name="edit-config"),
                ui.button("", lambda: self.open_external(config), icon_name="external-link", style="flat", tooltip="فتح في المحرر الافتراضي"),
            ),
            self.buttons_row(ui.button("إلغاء", lambda: self.close_dialog(card), style="flat"),
                             ui.button("حفظ", save, style="primary", name="settings-save")),
            width=580,
        )

    def config_editor(self) -> None:
        status = ui.label("")
        state = {"text": json.dumps(_load_config(), ensure_ascii=False, indent=2)}

        def validate():
            if not state["text"].strip():
                return "الملف فارغ.", None
            try:
                parsed = json.loads(state["text"])
            except json.JSONDecodeError as exc:
                return f"خطأ في صياغة JSON (السطر {exc.lineno}): {exc.msg}", None
            if not isinstance(parsed, dict):
                return "يجب أن يكون كائن JSON (object) على المستوى الأعلى.", None
            return "صحيح", parsed

        def changed(text):
            state["text"] = text
            message, parsed = validate()
            r.Rlabel_set_text(status, message)
            r.Rlabel_set_color(status, *ui.color(r.R_COLOR_SUCCESS if parsed is not None else r.R_COLOR_DANGER))

        def save():
            message, parsed = validate()
            if parsed is None:
                self.notify(message, "negative")
                return
            try:
                _save_config(parsed)
            except OSError as exc:
                self.notify(f"تعذّر الحفظ: {exc}", "negative")
                return
            self.notify("تم حفظ الإعدادات.", "positive")
            self.close_dialog(card)

        width, height = self.window_size()
        card = self.dialog(
            "تحرير ملف الإعدادات",
            self.muted("صيغة JSON. يمكنك إضافة أو إزالة أو تعديل أي مفتاح. سيُتحقق من صحة الصيغة قبل الحفظ."),
            ui.editor(state["text"], changed, language="JSON", grow=False, fill=1, name="config-text"),
            status,
            self.buttons_row(ui.button("إلغاء", lambda: self.close_dialog(card), style="flat"),
                             ui.button("حفظ", save, style="primary")),
            width=width - 60, height=height - 60,
        )
        changed(state["text"])

    def show_shortcuts(self) -> None:
        entries = [(text, shortcut) for text, shortcut, *_ in self.commands() if shortcut]
        entries += [("نقل الموضوع للأعلى/للأسفل", "Ctrl+↑↓"), ("لوحة الأوامر", "Ctrl+Shift+P")]
        rows = ui.vbox(spacing=6)
        for text, keys in entries:
            ui.add(rows, ui.hbox(ui.label(text), ui.spacer(), self.muted(keys)))
        card = self.dialog("اختصارات لوحة المفاتيح", ui.scroll(rows, fill=1),
                           self.buttons_row(ui.button("إغلاق", lambda: self.close_dialog(card), style="primary")),
                           height=min(560, self.window_size()[1] - 60))

    def open_about(self) -> None:
        info = self.info
        rows = ui.vbox(spacing=6)
        for key, value in (("الإصدار", info["version"]), ("Python", info["python_version"]),
                           ("النظام", info["platform"]), ("الواجهة", f"Raven {r.RAVEN_API_VERSION}")):
            ui.add(rows, ui.hbox(self.muted(key), ui.spacer(), ui.label(value)))
        ui.add(rows, ui.hbox(self.muted("ملف الإعدادات"), ui.label(info["config_path"], size=12, wrap=True, fill=1)))
        ui.add(rows, ui.button(info["repo_url"], lambda: r.Ropen_url(info["repo_url"]), style="flat"))
        card = self.dialog(
            info["name"], rows,
            self.buttons_row(ui.button("اختصارات لوحة المفاتيح", self.show_shortcuts, style="flat"),
                             ui.button("إغلاق", lambda: self.close_dialog(card), style="primary")),
            width=500,
        )

    # --- update check --------------------------------------------------------

    def _check_for_update(self) -> None:
        time.sleep(3)
        release = logic._fetch_latest_release_blocking()
        if not release:
            return
        tag = release.get("tag_name") or ""
        latest = logic._parse_version(tag)
        if not tag or latest <= logic._parse_version(self.info.get("version", "0")):
            return
        url = release.get("html_url") or self.info["repo_url"]

        def show():
            self.update = {"tag": tag, "url": url}
            self._build_header()
            if latest > logic._parse_version(load_update_last_seen()):
                self.notify(f"إصدار جديد {tag} متوفر\n{url}", "info", 12)
                save_update_last_seen(tag)

        ui.post(show)


def run_app() -> None:
    App().run()


if __name__ == "__main__":
    run_app()
