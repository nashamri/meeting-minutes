"""The dialog that edits a table of a topic: a grid of cells with handles to size its columns and rows,
the language of the table, and its source in Typst."""

from __future__ import annotations

import raven as r

import rvui as ui
from models import Article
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


def open_table_editor(app, article: Article, number: int | None) -> None:
    """Opens the dialog of the table (its number from 0), or of a new one when number is None. `app` is the App."""
    if number is None:
        spec = new_table(rows=2, columns=3)
    else:
        tables = find_tables(article.body)
        if number >= len(tables):
            app.notify("الجدول غير موجود.", "negative")
            return
        spec = tables[number]
    width, height = app.window_size()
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
                    app.column_drag = {"axis": "x", "sign": 1 if ltr else -1, "start": event.x, "size": state["widths"][c], "set": set_width, "done": show_grid}
                    return True
                return False

            ui.on_event(grip, on_grip)
            head = ui.hbox(ui.spacer(), app.muted(str(column + 1)), ui.spacer(), grip, spacing=0, width=column_width + GAP)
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
                r.Rtext_editor_set_font(editor, app.bold, 15.0)  # a header cell is shown in bold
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
                    app.column_drag = {"axis": "y", "start": event.y, "size": current, "set": set_height, "done": show_grid}
                    return True
                return False

            ui.on_event(grip, on_row_grip)
            ui.cell(table, app.muted(str(number + 1), valign=r.R_VALIGN_TOP), 0, 2 + number * 2)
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
            app.notify("لم يُعثر على جدول في المصدر.", "negative")
            return False
        spec.prelude_args, spec.columns = parsed[0].prelude_args, parsed[0].columns
        spec.cells, spec.has_hash = parsed[0].cells, parsed[0].has_hash
        spec.lang, spec.wrapped = parsed[0].lang, parsed[0].wrapped
        return True

    lang_row = ui.hbox(spacing=4)

    def show_lang():
        """The language of the table: written around it as `#context { set text(lang: ...) ... }`."""
        ui.clear(lang_row)
        ui.add(lang_row, app.muted("لغة الجدول:"))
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
            app.toggle_article(article, True)

        def undo():
            if article.body != after:  # the text was edited since: going back would lose that
                app.notify("لا يمكن التراجع عن الجدول: عُدّل نص الموضوع بعده.", "warning")
                return
            article.body = before
            app.toggle_article(article, True)

        app.close_dialog(card)
        app.record("إضافة جدول" if number is None else "تعديل جدول", do, undo)
        app.notify("تم إضافة الجدول." if number is None else "تم تحديث الجدول.", "positive")

    card = app.dialog(
        "محرر الجدول" if number is None else f"تعديل الجدول {number + 1}",
        tabs, lang_row, holder,
        app.buttons_row(ui.button("إلغاء", lambda: app.close_dialog(card), style="flat"),
                         ui.button("حفظ", save, style="primary", name="table-save")),
        width=width - 48, height=height - 60,
    )
    show(False)
