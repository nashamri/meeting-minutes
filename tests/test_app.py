"""Drives the real app without a screen: clicks and types into its widgets, then
checks the model and the files. Run with tests/run.sh (a throwaway HOME)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import raven as r

import app as appmodule
import logic
import main
from models import Article
from typst_io import read_meeting

failures: list[str] = []


def check(name: str, condition, detail="") -> None:
    print(("ok    " if condition else "FAIL  ") + name + ("" if condition else f"   {detail!r}"))
    if not condition:
        failures.append(name)


def frames(count=4) -> None:
    for _ in range(count):
        r.Rdraw_frame()


def until(condition, seconds=40.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        frames(1)
        if condition():
            frames()
            return True
        time.sleep(0.005)
    return False


def find(name: str) -> int:
    widget = r.Rwidget_find(app.window, name)
    for dialog in reversed(app.dialogs):
        if widget != r.R_INVALID_ID:
            break
        widget = r.Rwidget_find(dialog, name)
    return widget


def click(name: str) -> None:
    widget = find(name)
    if widget == r.R_INVALID_ID:
        check(f"widget {name} exists", False)
        return
    r.Rwidget_scroll_into_view(widget)
    frames(30)
    x, y, w, h = r.Rwidget_get_rect(widget)
    r.Rwindow_inject_mouse_move(app.window, x + w / 2, y + h / 2)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, True)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, False)
    frames()


def key(code, modifiers=0) -> None:
    r.Rwindow_inject_key(app.window, code, True, modifiers)
    r.Rwindow_inject_key(app.window, code, False, 0)
    frames()


def type_combo(name: str, text: str) -> None:
    """Into the text of an editable combo box: a click puts the cursor there (focus alone does not)."""
    click(name)
    r.Rwindow_inject_text(app.window, text)
    frames()


def type_into(name: str, text: str) -> None:
    widget = find(name)
    r.Rwidget_focus(widget)
    frames()
    r.Rwindow_inject_text(app.window, text)
    frames()


app = appmodule.App()
app.start()
r.Rset_animations_enabled(False)
frames()
meeting = app.meeting

# --- front matter
check("starts clean", not app.is_dirty())
fresh_notes = {k: r.Rlabel_get_text(m["note"]) for k, m in app.marks.items()}
check("a new form shows no complaints", not any("مطلوب" in t or "لم أفهم" in t or "اكتب" in t for t in fresh_notes.values()), fresh_notes)
# the picker starts on today: choosing today must still fill the empty field
check("the date starts empty", meeting.date == "", meeting.date)
click("datepick")
key(r.R_KEY_ENTER)
until(lambda: meeting.date != "", 3)
check("choosing today in the picker fills the date", meeting.date == logic._date_to_display(time.strftime("%Y-%m-%d")), meeting.date)
meeting.date = ""
r.Rtext_input_set_text(find("date"), "")
r.Rcombo_box_set_text(find("committee"), "لجنة الاختبار")
meeting.name = "لجنة الاختبار"
type_into("number", "7")
type_into("year", "14x4\u0668\u0647\u0640" "59")
check("the academic year takes digits only, four at most", meeting.academic_year == "1448", meeting.academic_year)
type_combo("time", "1:30 م")
check("number becomes a word", meeting.number == "السابعة", meeting.number)
check("time becomes a phrase", meeting.time == "الواحدة والنصف ظهراً", meeting.time)
check("time is kept as 24-hour", meeting.time_digital == "13:30", meeting.time_digital)
type_into("number", "x5\u0663" "9")
check("the meeting number takes digits only, two at most", meeting.number_num == "75", meeting.number_num)
r.Rtext_input_set_text(find("number"), "7")
meeting.number_num = "7"
logic._sync_number_word(meeting)
note = lambda key: r.Rlabel_get_text(app.marks[key]["note"])
check("the sentence for the minutes is shown", "الواحدة والنصف ظهراً" in note("time"), note("time"))
for typed, expected in (("9 ص", "09:00"), ("١٣٣٠", "13:30"), ("5", "17:00"), ("12 ظهراً", "12:00"), ("8:05", "08:05"),
                        ("12:30 ص", "00:30"), ("25:00", None), ("بلا", None), ("8:5", None), ("1:30 ز", None)):
    check(f"time {typed!r} reads as {expected}", logic._parse_time_text(typed) == expected, logic._parse_time_text(typed))
check("the list has the half hours", logic._time_choices()[0] == "7:00 ص" and "1:30 م" in logic._time_choices())
type_combo("time", "x")
check("a time that is not understood is kept as written", "x" in meeting.time and meeting.time_digital == "", (meeting.time, meeting.time_digital))
check("and said to be free text, not an error", "نص حر" in note("time") and "time" not in app.blocking_problems(), note("time"))
app.show_errors = False
key(r.R_KEY_BACKSPACE)
check("the time is understood again once corrected", meeting.time_digital == "13:30" and "نص حر" not in note("time"), note("time"))
check("typing makes it dirty", app.is_dirty())
# --- a save with the form not filled
meeting.date = "11 / 12 / 2026"
saved_name, saved_year = meeting.name, meeting.academic_year
meeting.name, meeting.academic_year = "", ""
app.switch_tab(appmodule.ARTICLES)
check("an unfilled form refuses the save", app.destination() is None)
check("and opens the form", app.active_tab == appmodule.FRONT)
check("with the missing fields noted", "مطلوب" in note("name") and "مطلوبة" in note("year"), (note("name"), note("year")))
meeting.name, meeting.academic_year = saved_name, saved_year
app.refresh_marks()
check("the notes go once it is filled", note("name") == "" and note("year") == "", (note("name"), note("year")))
check("a filled form gives its folder", app.destination() is not None)
meeting.date, saved_time = "", meeting.time_digital
meeting.time_digital, meeting.time = "", ""
app.switch_tab(appmodule.ARTICLES)
check("an empty date and time refuse the save", app.destination() is None and app.active_tab == appmodule.FRONT)
check("and are noted as required", "مطلوب" in note("date") and "مطلوب" in note("time"), (note("date"), note("time")))
meeting.date = "11 / 12 / 2026"
r.Rtext_input_set_text(find("date"), "11 / 12 / 2026")
meeting.time_digital = saved_time
logic._sync_time_phrase(meeting)
app.refresh_marks()
check("a date in its own words is kept, not refused", (setattr(meeting, "date", "غلط"), "date" not in app.blocking_problems())[1])
meeting.date = "11 / 12 / 2026"
app.refresh_marks()
# an older meeting with its own wording: shown and kept, never refused
saved = (meeting.time, meeting.time_digital)
meeting.time, meeting.time_digital = "الثانية ععشرة مساءً", ""
app.build_front()
check("an older time is shown as it was", app.time_text() == "الثانية ععشرة مساءً" and meeting.time == "الثانية ععشرة مساءً", app.time_text())
check("and does not stop a save", "time" not in app.blocking_problems() and "نص حر" in r.Rlabel_get_text(app.marks["time"]["note"]))
meeting.time, meeting.time_digital = saved
app.build_front()
# code of an article that the app does not edit (a helper such as hl) survives a save and a read
import typst_io
helper = '#let hl(color, body) = highlight(fill: color)[#body]'
page = typst_io._render_article(typst_io.Article(title="t", body="x hl(yellow, 1)", extra=helper))
check("an article keeps its own helper when written", helper in page and page.index(helper) < page.index("#let title"))
check("and finds it again when read", typst_io._extract_extra(page) == helper, typst_io._extract_extra(page))
check("an ordinary article has none", typst_io._extract_extra(typst_io._render_article(typst_io.Article(title="t"))) == "")
click("add-member")
type_into("member-0", "د. سارة")
check("member typed", [m.name for m in meeting.members] == ["د. سارة"], meeting.members)
app.switch_tab(appmodule.END)
check("the signatures show the name just typed", r.Rlabel_get_text(find("sign-0")) == "د. سارة", r.Rlabel_get_text(find("sign-0")))
app.switch_tab(appmodule.FRONT)

# --- topics
click("tab-1")
click("add-article")
type_into("title-0", "الموضوع الأول")
type_into("body-0", "السطر الأول")
key(r.R_KEY_ENTER)
type_into("body-0", "السطر الثاني")
article = meeting.articles[0]
check("title typed", article.title == "الموضوع الأول", article.title)
check("body typed", article.body == "السطر الأول\nالسطر الثاني", article.body)

editor = find("body-0")
r.Rtext_editor_select(editor, 0, 0, 0, len("السطر".encode()))
click("bold-0")
check("bold wraps the selection", article.body.startswith("*السطر* الأول"), article.body)
r.Rtext_editor_select(editor, 0, 0, 1, 3)
click("list-0")
check("list prefixes both lines", article.body.split("\n") == ["- *السطر* الأول", "- السطر الثاني"], article.body)
r.Rtext_editor_set_cursor(editor, 1, len("- السطر الثاني".encode()))
click("link-0")
r.Rwindow_inject_text(app.window, "example.org")
frames()
check("link: the caret waits after https://", '#link("https://example.org")[النص]' in article.body, article.body)

# --- a table
click("add-table-0")
type_into("cell-0", "خلية")
click("table-save")
check("table added to the body", "#table(" in article.body and "[خلية]" in article.body, article.body)
shown = r.Rtext_editor_get_text(find("body-0"))
check("the editor shows a marker instead", "⟦جدول 1⟧" in shown and "#table" not in shown, shown)
r.Rtext_editor_set_cursor(find("body-0"), 0, 0)
type_into("body-0", "مقدمة ")
check("editing keeps the table", article.body.startswith("مقدمة ") and "[خلية]" in article.body, article.body)
# a double click on the mark of a table opens it
check("the table is listed under the description", find("edit-table-0-0") != r.R_INVALID_ID)
editor = find("body-0")
shown = r.Rtext_editor_get_text(editor).split("\n")
marker_line = next(i for i, line in enumerate(shown) if "⟦جدول 1⟧" in line)
r.Rtext_editor_set_cursor(editor, marker_line, 2)
opened_before = len(app.dialogs)
app.edit_table_at_cursor(article, editor)
check("the table under the cursor is opened for editing", len(app.dialogs) == opened_before + 1)
click("table-save")
# cells that are only text are shown without their code
import typst_tables as _tt
for code, expected in (('"1"', ("plain", "1")), ('strong("#")', ("strong", "#")), ('"A" + linebreak() + "B"', ("plain", "A\nB")),
                       ('"say \\"hi\\""', ("plain", 'say "hi"')), ('link("https://x.org")[y]', ("plain", "[y](https://x.org)")),
                       ('"a" + link("u")[b] + linebreak() + "c"', ("plain", "a[b](u)\nc")), ("table.cell(colspan: 2)[x]", None),
                       ('strong("a") + "b"', None), ('"a" + other("b")', None)):
    got = _tt.cell_readable(code)
    check(f"the cell {code} is read as {expected}", got == expected, got)
    if got:
        check(f"and written back as {code}", _tt.cell_readable(_tt.cell_from_readable(*got)) == got, _tt.cell_from_readable(*got))
raw_table = _tt.new_table(2, 2)
for cell, code in zip(raw_table.cells, ['strong("#")', '"x" + linebreak() + "y"', '"1"', 'link("https://a.b")[l]']):
    cell.content, cell.bracketed = code, False
cells_article = Article(title="خلايا", body=_tt.serialize_table(raw_table))
meeting.articles.append(cells_article)
app.table_editor(cells_article, 0)
frames(4)
check("a header cell shows its text, not strong(...)", r.Rtext_editor_get_text(find("cell-0")) == "#", r.Rtext_editor_get_text(find("cell-0")))
check("a cell with lines shows the lines", r.Rtext_editor_get_text(find("cell-1")) == "x\ny", r.Rtext_editor_get_text(find("cell-1")))
check("and a link is [label](address)", r.Rtext_editor_get_text(find("cell-3")) == "[l](https://a.b)", r.Rtext_editor_get_text(find("cell-3")))
click("table-raw")
check("the code can be shown instead", r.Rtext_editor_get_text(find("cell-0")) == 'strong("#")', r.Rtext_editor_get_text(find("cell-0")))
click("table-raw")
type_into("cell-2", "7")
click("table-save")
check("only the cell that was edited is written again", '"x" + linebreak() + "y"' in cells_article.body and 'link("https://a.b")[l]' in cells_article.body
      and 'strong("#")' in cells_article.body and ('"17"' in cells_article.body or '"71"' in cells_article.body), cells_article.body)
meeting.articles.remove(cells_article)
app.build_articles()

# a right click on the mark of a table has a menu to edit or delete it
def click_in(root, name):
    widget = r.Rwidget_find(root, name)
    x, y, w, h = r.Rwidget_get_rect(widget)
    r.Rwindow_inject_mouse_move(app.window, x + w / 2, y + h / 2)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, True)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, False)
    frames(6)


from typst_tables import new_table as _new_table, serialize_table as _serialize_table
menu_article = Article(title="قائمة", body=_serialize_table(_new_table(2, 2)) + "\n\nنص بعده")
meeting.articles.append(menu_article)
app.expanded.add(id(menu_article))
app.switch_tab(appmodule.ARTICLES)
app.build_articles()
frames(4)
menu_index = len(meeting.articles) - 1
menu_editor = find(f"body-{menu_index}")
r.Rwidget_scroll_into_view(menu_editor)
frames(10)
mx, my, mw, mh = r.Rwidget_get_rect(menu_editor)
r.Rwindow_inject_mouse_move(app.window, mx + mw - 30, my + 22)
r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_RIGHT, True)
frames(4)
r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_RIGHT, False)
frames(4)
check("a right click on the mark of a table opens its menu", r.Rwidget_find(app.open_menu, "menu-edit") != r.R_INVALID_ID and r.Rwidget_find(app.open_menu, "menu-delete") != r.R_INVALID_ID)
dialogs_before = len(app.dialogs)
click_in(app.open_menu, "menu-edit")
check("and its first entry edits the table", len(app.dialogs) == dialogs_before + 1)
click("table-save")
r.Rwindow_inject_mouse_move(app.window, mx + mw - 30, my + 22)
r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_RIGHT, True)
frames(4)
r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_RIGHT, False)
frames(4)
click_in(app.open_menu, "menu-delete")
check("and the second deletes it, as a step that can be taken back", "table(" not in menu_article.body and "نص بعده" in menu_article.body, menu_article.body)
app.undo()
check("undo brings the table back", "table(" in menu_article.body)
meeting.articles.remove(menu_article)
app.build_articles()

# the language of a table: `#context { set text(lang: "en") table(...) }` is read as a setting of the table
from typst_tables import find_tables as _find, serialize_table as _ser
wrapped_src = 'مقدمة\n#context {\nset text(lang: "en")\ntable(\n  columns: 2,\n  strong("a"), "b",\n)\n}\nخاتمة'
wrapped = _find(wrapped_src)[0]
check("a table inside the language wrapper is read with its language", wrapped.lang == "en" and wrapped.wrapped, (wrapped.lang, wrapped.wrapped))
check("and the wrapper is part of what the marker hides", wrapped_src[wrapped.raw_start:wrapped.raw_end].startswith("#context") and wrapped_src[wrapped.raw_start:wrapped.raw_end].endswith("}"))
shown_text, shown_sources = logic._body_to_display(wrapped_src)
check("the marker stands for the whole of it", "#context" not in shown_text and shown_text.count("⟦جدول 1⟧") == 1, shown_text)
check("and the text comes back as it was", logic._display_to_body(shown_text, shown_sources) == wrapped_src)
wrapped.lang = ""
check("without a language the table is written alone", _ser(wrapped).startswith("#table(") and "#context" not in _ser(wrapped))
wrapped.lang = "ar"
check("and with one, wrapped, as code", _ser(wrapped).startswith("#context {") and 'set text(lang: "ar")' in _ser(wrapped) and "\n  table(" in _ser(wrapped))
check("a table without the wrapper has no language", _find("x #table(columns: 1, [a])")[0].lang == "")
old_body = article.body
click("add-table-0")
click("table-lang-en")
english_cells = [r.Rwidget_get_rect(find(f"cell-{i}")) for i in (0, 1)]
check("an English table reads from the left", english_cells[0][0] < english_cells[1][0], english_cells)
type_into("cell-0", "x")
click("table-save")
check("a new table can be set in English", 'set text(lang: "en")' in article.body and article.body.count("table(") == old_body.count("table(") + 1, article.body[-160:])
check("and is listed with its language", find("edit-table-0-1") != r.R_INVALID_ID)
article.body = old_body
app.toggle_article(article, True)

# the table editor: widths of the view, and the height of the cells
click("edit-table-0-0")
before = r.Rwidget_get_rect(find("cell-0"))
def drag_grip(column, dx):
    gx, gy, gw, gh = r.Rwidget_get_rect(find(f"grip-{column}"))
    cx, cy = gx + gw / 2, gy + gh / 2
    r.Rwindow_inject_mouse_move(app.window, cx, cy)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, True)
    frames(2)
    for step in range(1, 7):
        r.Rwindow_inject_mouse_move(app.window, cx + dx * step / 6, cy)
        frames(1)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, False)
    frames(6)


drag_grip(0, -60)  # the handle is on the left edge of the column in this right-to-left table: going left widens
after = r.Rwidget_get_rect(find("cell-0"))
check("dragging the handle to the left widens the column", after[2] > before[2] + 40, (before, after))
drag_grip(0, 400)
narrow = r.Rwidget_get_rect(find("cell-0"))
check("dragging right narrows it, down to a minimum", narrow[2] < after[2] and narrow[2] >= 90, (after, narrow))
def drag_row_grip(row, dy):
    gx, gy, gw, gh = r.Rwidget_get_rect(find(f"rowgrip-{row}"))
    cx, cy = gx + gw / 2, gy + gh / 2
    r.Rwindow_inject_mouse_move(app.window, cx, cy)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, True)
    frames(2)
    for step in range(1, 7):
        r.Rwindow_inject_mouse_move(app.window, cx, cy + dy * step / 6)
        frames(1)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, False)
    frames(6)


row_before = r.Rwidget_get_rect(find("cell-0"))
drag_row_grip(0, 80)
row_after = r.Rwidget_get_rect(find("cell-0"))
check("dragging the handle of a row down makes it taller", row_after[3] > row_before[3] + 40, (row_before, row_after))
drag_row_grip(0, -500)
row_small = r.Rwidget_get_rect(find("cell-0"))
check("and up makes it shorter, down to a minimum", row_small[3] < row_after[3] and row_small[3] >= 40, (row_after, row_small))
check("the buttons of the height are gone", find("rows-tall") == r.R_INVALID_ID)
# resizing leaves the view where it was
def scroller_of(name):
    widget = find(name)
    while widget != r.R_INVALID_ID and r.Rwidget_get_type(widget) != r.R_WIDGET_SCROLL_BOX:
        widget = r.Rwidget_get_parent(widget)
    return widget


drag_row_grip(0, 800)  # taller than the dialog: it can be scrolled
frames(4)
r.Rscroll_box_set_offset(scroller_of("cell-0"), 0.0, 120.0)
frames(4)
view_before = r.Rscroll_box_get_offset(scroller_of("cell-0"))
drag_grip(0, -30)
view_now = r.Rscroll_box_get_offset(scroller_of("cell-0"))
check("the view was scrolled before the resize", view_before[1] > 50, view_before)
check("after resizing a column the view stays where it was", abs(view_now[1] - view_before[1]) < 2 and abs(view_now[0] - view_before[0]) < 2, (view_before, view_now))
drag_row_grip(1, 20)
view_row = r.Rscroll_box_get_offset(scroller_of("cell-0"))
check("and after resizing a row", abs(view_row[1] - view_before[1]) < 2, (view_before, view_row))
# the horizontal bar is drawn over the cells at the bottom: a click on it reaches the bar, not a cell
box = scroller_of("cell-0")
r.Rscroll_box_set_offset(box, 0.0, 0.0)
frames(4)
drag_grip(0, -600)
frames(4)
box = scroller_of("cell-0")
r.Rscroll_box_set_offset(box, 0.0, 0.0)
frames(4)
sx, sy, sw, sh = r.Rwidget_get_rect(box)
r.Rwindow_inject_mouse_move(app.window, sx + sw - 30, sy + sh - 4)  # the track at the far end: a click there pages towards it
r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, True)
r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, False)
frames(8)
moved = r.Rscroll_box_get_offset(box)
check("a click on the horizontal bar over the cells scrolls, and is not taken by a cell", abs(moved[0]) > 5, moved)
click("table-save")
check("changing the view does not change the table", article.body.count("[خلية]") == 1 and "#table(" in article.body, article.body)

# --- order
click("add-article")
type_into("title-1", "الموضوع الثاني")
r.Rwidget_focus(find("title-1"))
frames()
key(r.R_KEY_UP, r.R_MOD_CTRL)
check("Ctrl+Up moves the focused topic", [a.title for a in meeting.articles] == ["الموضوع الثاني", "الموضوع الأول"],
      [a.title for a in meeting.articles])
app.move_article(meeting.articles[0], 1)
frames()

def drag(from_article, to_article):
    for article in (from_article, to_article):
        app.toggle_article(article, False)
    frames(30)
    r.Rwidget_scroll_into_view(app.rows[id(from_article)]["card"])
    frames(30)
    x, y, w, h = r.Rwidget_get_rect(app.rows[id(from_article)]["card"])
    tx, ty, tw, th = r.Rwidget_get_rect(app.rows[id(to_article)]["card"])
    handle_x, handle_y = x + w - 22, y + h / 2  # the handle is at the right edge
    r.Rwindow_inject_mouse_move(app.window, handle_x, handle_y)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, True)
    frames()
    for step in range(1, 11):
        r.Rwindow_inject_mouse_move(app.window, handle_x - 100 * step / 10, handle_y + (ty + th / 2 - handle_y) * step / 10)
        frames(1)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, False)
    frames(30)


first, second = meeting.articles
drag(second, first)
check("dragging a topic reorders", meeting.articles == [second, first], [a.title for a in meeting.articles])
drag(second, first)
check("and drags back", meeting.articles == [first, second], [a.title for a in meeting.articles])

# --- save, read back
key(r.R_KEY_S, r.R_MOD_CTRL)
folder = main.load_meetings_root() / "لجنة الاختبار" / "1448" / "07" / "المحضر"
check("Ctrl+S wrote the meeting", (folder / "main.typ").is_file(), folder)
check("saved means clean", not app.is_dirty())
loaded = read_meeting(folder)
check("members read back", loaded.members == meeting.members, loaded.members)
check("topics read back", [(a.title, a.body.strip()) for a in loaded.articles] == [(a.title, a.body.strip()) for a in meeting.articles],
      loaded.articles)

# --- export
app.compile()
check("while the PDF is made, the preview shows the shape of the pages", find("export-skeleton") != r.R_INVALID_ID and app.active_tab == appmodule.PDF)
check("export makes a PDF", until(lambda: app.has_pdf() and app.history[-1][1].startswith("تم التصدير")), app.history[-3:])
frames()
check("and the placeholder is gone once the file is there", find("export-skeleton") == r.R_INVALID_ID)
if r.Rpdf_is_available():
    check("the PDF is shown by the viewer, not as pictures", app.page_total > 0 and not app.pages and r.Rwidget_is_valid(app.pdf_view), (app.page_total, app.pages))
    app.switch_tab(appmodule.PDF)
    frames()
    app._on_resize(app.window, 900, 700)  # what the window calls when its size changes (not done by a headless window)
    frames(3)
    check("the viewer is put away while the window is resized", r.Rwidget_get_visibility(app.pdf_view) == r.R_COLLAPSED)
    check("and the placeholder of the page is shown instead", find("export-skeleton") != r.R_INVALID_ID)
    check("and the viewer is back once the size is still, without the placeholder", until(lambda: r.Rwidget_get_visibility(app.pdf_view) == r.R_VISIBLE, 5) and find("export-skeleton") == r.R_INVALID_ID)
    # a click on a link of the PDF opens it: a fake xdg-open writes the address where the test can read it
    import os
    import stat
    import tempfile

    bin_dir = Path(tempfile.mkdtemp())
    opened_file = bin_dir / "opened.txt"
    fake = bin_dir / "xdg-open"
    fake.write_text(f'#!/bin/sh\necho "$1" >> "{opened_file}"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    app.undo_stack.clear()
    meeting.articles.append(Article(title="رابط", body='#link("https://example.org/linktest")[#block(width: 100%, height: 12cm)]'))
    app.compile()
    until(lambda: app.history[-1][1].startswith("تم التصدير") and app.history[-1][0] != "", 40)
    frames(10)
    r.Rpdf_view_set_fit(app.pdf_view, r.R_PDF_FIT_PAGE)
    frames(10)
    x0, y0, w0, h0 = r.Rwidget_get_rect(app.pdf_view)
    for page in range(app.page_total):
        r.Rpdf_view_set_page(app.pdf_view, page)
        frames(6)
        for gy in range(1, 12):
            for gx in range(1, 12):
                r.Rwindow_inject_mouse_move(app.window, x0 + w0 * gx / 12, y0 + h0 * gy / 12)
                r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, True)
                r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_LEFT, False)
                frames(1)
        time.sleep(0.3)
        if opened_file.exists():
            break
    opened = opened_file.read_text() if opened_file.exists() else ""
    check("a click on a link of the PDF opens its address", "https://example.org/linktest" in opened, opened)
    meeting.articles.pop()
else:
    check("the PDF is shown as pictures of its pages", len(app.pages) > 0, app.pages)

# --- spell check
meeting.articles[1].body = "هذا نص فيه كلمةة خاطئة"
app.build_articles()
app.check_all()
check("spell check of all topics ends", until(lambda: app.spell_all_status is not None, 90), app.history[-3:])
check("it finds the wrong word", app.check_status[id(meeting.articles[1])] == 1, app.check_status)
import spell_check

check("a hamza left out is noticed", [i.word for i in spell_check.check_text("ذهب الى القسم")] == ["الى"],
      spell_check.check_text("ذهب الى القسم"))
check("vowel marks and attached particles are accepted", not spell_check.check_text("وَبِمُقترحاتهم سنناقشها"),
      spell_check.check_text("وَبِمُقترحاتهم سنناقشها"))
check("the right word is suggested", "إلى" in spell_check.get_suggestions("الى"), spell_check.get_suggestions("الى"))
app.spell_check(meeting.articles[1])
check("the dialog lists it", until(lambda: find("suggest-0") != r.R_INVALID_ID))
click("suggest-0")
until(lambda: r.Rwidget_find(app.dialogs[-1], "suggestion-0") != r.R_INVALID_ID, 60)
old_body = meeting.articles[1].body
click("suggestion-0")
check("a suggestion replaces the word", meeting.articles[1].body != old_body and "كلمةة" not in meeting.articles[1].body,
      meeting.articles[1].body)
app.close_dialog(app.dialogs[-1])
frames(30)

# --- filtering the topics of the open meeting
check("finding ignores diacritics, alef forms and case", logic._article_matches(Article(title="ترقيةُ أستاذ Smith"), "ترقيه استاذ smith"))
check("every word has to be there", not logic._article_matches(Article(title="ترقية أستاذ"), "ترقية دكتور"))
extra = Article(title="موضوع فريد للتصفية", body="x")
meeting.articles.append(extra)
app.switch_tab(appmodule.ARTICLES)
app.build_articles()
total = len(meeting.articles)
visible = lambda a: r.Rwidget_get_visibility(app.rows[id(a)]["card"]) == r.R_VISIBLE
click("filter-toggle")
type_into("filter-field", "فريد")
check("the filter shows only the match", [visible(a) for a in meeting.articles].count(True) == 1 and visible(extra))
check("and counts them", r.Rlabel_get_text(app.filter_count).startswith("1 "), r.Rlabel_get_text(app.filter_count))
click("filter-toggle")
check("switching it off shows every topic", all(visible(a) for a in meeting.articles) and app.filter_text == "")
r.Rwidget_focus(find("add-article"))
frames()
key(r.R_KEY_SLASH)
until(lambda: app.filter_open, 3)
r.Rwindow_inject_text(app.window, "/")
frames()
check("the slash key opens the filter, with the cursor in it and no slash typed", app.filter_open and r.Rwidget_is_focused(find("filter-field")) and app.filter_text == "", app.filter_text)
r.Rwindow_inject_text(app.window, "ا/ب")
frames()
check("a slash typed in a field stays text", app.filter_text == "ا/ب" and app.filter_open, app.filter_text)
key(r.R_KEY_ESCAPE)
check("Esc closes the filter and shows every topic", not app.filter_open and app.filter_text == "" and all(visible(a) for a in meeting.articles))
meeting.articles.remove(extra)
app.build_articles()

# --- the search of the meetings, without the screen
from models import Meeting as _Meeting
search_root = Path(tempfile.mkdtemp())
for year, number, titles in (("1447", "02", ["ترقية الدكتور وائل", "مذكرة كلية الأداب"]), ("1447", "10", ["طلبات صرف بدل التميّز"]), ("1448", "01", ["ترقية أستاذ"])):
    m = _Meeting(name="المجلس العلمي", number_num=number, academic_year=year, date="1 / 1 / 2026", time_digital="10:00")
    m.articles = [Article(title=t, body="الطلاب والطالبات") for t in titles]
    typst_io.write_meeting(m, search_root / "المجلس العلمي" / year / number / "المحضر")
found = logic._search_articles(search_root, "ترقيه")
check("search ignores alef and ya forms and ta marbuta", [h.article_title for h in found] == ["ترقية أستاذ", "ترقية الدكتور وائل"], [h.article_title for h in found])
check("the newest meeting comes first", [h.meeting_label.split(" / ")[1:] for h in found] == [["1448", "01"], ["1447", "02"]], [h.meeting_label for h in found])
check("every word has to be there", [h.article_title for h in logic._search_articles(search_root, "ترقية دكتور")] == ["ترقية الدكتور وائل"])
check("the diacritics of the topic do not matter", len(logic._search_articles(search_root, "التميز")) == 1)
hit = logic._search_articles(search_root, "طلاب")[0]
check("the match is a piece of its own, in the snippet", any(match and "طلاب" in text for text, match in hit.pieces) and hit.field_label == "الوصف", hit.pieces)
check("a search with no words finds nothing", logic._search_articles(search_root, "  ") == [])

# --- search, palette
app.open_search()
type_into("search-field", "السطر")
key(r.R_KEY_ENTER)
check("search finds the topic", until(lambda: find("hit-0") != r.R_INVALID_ID, 20))
check("results are grouped under the meeting", find("open-meeting-0") != r.R_INVALID_ID)
check("there is no scope choice any more", find("scope-0") == r.R_INVALID_ID and find("scope-1") == r.R_INVALID_ID)
key(r.R_KEY_ESCAPE)
frames(30)
key(r.R_KEY_P, r.R_MOD_CTRL | r.R_MOD_SHIFT)
check("Ctrl+Shift+P opens the palette", find("picker-search") != r.R_INVALID_ID)
type_into("picker-search", "الاعتماد")
key(r.R_KEY_ENTER)
frames(30)
check("the palette runs a command", app.active_tab == appmodule.END, app.active_tab)

# --- templates and a new meeting
app.save_meeting_template()
frames()
click("template-save")
check("meeting template saved", len(main.load_meeting_templates()) == 1)
app.new_meeting()
frames()
click("new-blank")
check("new meeting is empty and clean", not meeting.articles and not meeting.name and not app.is_dirty(), meeting)
app.apply_meeting_template(main.load_meeting_templates()[0])
frames()
check("template restores members", [m.name for m in meeting.members] == ["د. سارة"] and meeting.name == "لجنة الاختبار", meeting)

# --- saving over another meeting asks first
meeting.number_num = "7"
meeting.academic_year, meeting.date, meeting.time_digital = "1448", "11 / 12 / 2026", "13:30"
before = (folder / "main.typ").read_bytes()
app.save()
frames()
check("same number: asks before replacing", app.dialogs and (folder / "main.typ").read_bytes() == before)
click("confirm-ok")
check("after confirming, replaced", (folder / "main.typ").read_bytes() != before)

# --- closing with unsaved work
meeting.invitees = "ضيف"
check("closing with changes is held back", app._on_close(app.window, None) == 0)
frames()

# --- two topics that are equal are still two topics
app.reset_blank()
app.add_article()
app.add_article()
frames()
one, two = meeting.articles
check("equal topics have their own fields", find("title-0") != r.R_INVALID_ID and find("title-1") != r.R_INVALID_ID)
app.remove_article(two)
frames()
check("deleting the second of two equal topics keeps the first", len(meeting.articles) == 1 and meeting.articles[0] is one)

# --- a withdrawn topic
import tempfile
app.reset_blank()
for title in ("الأول", "الثاني", "الثالث"):
    app.add_article()
    meeting.articles[-1].title = title
a1, a2, a3 = meeting.articles
app.switch_tab(appmodule.ARTICLES)
app.toggle_withdrawn(a2)
frames()
check("a topic can be withdrawn", a2.withdrawn and not a1.withdrawn)
check("it is marked", find("withdrawn-1") != r.R_INVALID_ID)
check("the minutes number skips it", app.minutes_number(0) == 1 and app.minutes_number(2) == 2, (app.minutes_number(0), app.minutes_number(2)))
check("withdrawing makes the meeting dirty", app.is_dirty())
folder_w = Path(tempfile.mkdtemp()) / "m"
typst_io.write_meeting(meeting, folder_w)
main_text = (folder_w / "main.typ").read_text(encoding="utf-8")
lines = [l for l in main_text.splitlines() if "#include" in l]
check("main.typ comments out its include, as by hand", [l.startswith("//") for l in lines] == [False, True, False], lines)
check("its file is still written", len(list((folder_w / "articles").glob("*.typ"))) == 3)
back = typst_io.read_meeting(folder_w)
check("and it comes back withdrawn", [a.withdrawn for a in back.articles] == [False, True, False] and back.articles[1].title == "الثاني", [(a.title, a.withdrawn) for a in back.articles])
typst_io.write_meeting(back, folder_w)
check("saving again keeps the file of a withdrawn topic", len(list((folder_w / "articles").glob("*.typ"))) == 3)
check("the tab counts only the topics in the minutes", (app._periodic(), app.tab_count)[1] == 2, app.tab_count)
app.undo()
check("undo brings it back to the minutes", not a2.withdrawn and find("withdrawn-1") == r.R_INVALID_ID)
check("a hand-commented include with spaces is read", typst_io._extract_article_includes('#include "articles/a.typ"\n  //   #include "articles/b.typ"\n') == [("a.typ", False), ("b.typ", True)])
check("and counts all three again after undo", (app._periodic(), app.tab_count)[1] == 3, app.tab_count)

# --- the font of the app
check("the font of the app is Plex by default", main.load_ui_font() == "plex")
for font_key in main.UI_FONTS:
    main.save_ui_font(font_key)
    app.restyle()
    frames()
    check(f"the {font_key} font loads and is used", app.font != r.R_INVALID_ID and app.bold != r.R_INVALID_ID and all((appmodule._ASSETS / f).is_file() for f in main.UI_FONTS[font_key][1:]), font_key)
main.save_ui_font("plex")
app.restyle()
try:
    main.save_ui_font("comic")
    check("an unknown font is refused", False)
except ValueError:
    check("an unknown font is refused", True)

# --- the dialogs follow the size of the window
for leftover in list(app.dialogs):
    app.close_dialog(leftover)
frames()
app.open_search()
frames()
search_card = app.dialogs[-1]
big = r.Rwidget_get_rect(search_card)
app.open_settings()
frames()
settings_card = app.dialogs[-1]
r.Rwindow_set_size(app.window, 700, 520)
frames(2)
app._watch_size()  # what the timer does when the callback of the window did not tell
frames(4)
small_search = r.Rwidget_get_rect(search_card)
small_settings = r.Rwidget_get_rect(settings_card)
check("a dialog is no wider than the smaller window", small_search[2] <= 700 - 48 and small_settings[2] <= 700 - 48, (small_search, small_settings))
check("one that filled the window keeps filling it", small_search[3] <= 520 and small_search[3] >= 520 - 130, small_search)
save_rect = r.Rwidget_get_rect(find("settings-save"))
check("the settings fit a short window, with their buttons inside", small_settings[3] <= 520 and save_rect[1] + save_rect[3] <= small_settings[1] + small_settings[3] + 1, (small_settings, save_rect))
r.Rwindow_set_size(app.window, 1300, 900)
frames(2)
app._watch_size()
frames(4)
large_search = r.Rwidget_get_rect(search_card)
check("and grows with it", large_search[3] > small_search[3] + 200 and large_search[2] >= small_search[2], (small_search, large_search))
original_size = main.load_font_size()
spinner = find("size-font")
r.Rspin_box_set_value(spinner, 9999.0)
check("the font size is a number field kept between its limits", spinner != r.R_INVALID_ID and r.Rspin_box_get_value(spinner) <= main.MAX_FONT_SIZE, r.Rspin_box_get_value(spinner))
r.Rspin_box_set_value(spinner, float(original_size + 1))
click("settings-save")
check("the size typed in the number field is saved", main.load_font_size() == original_size + 1, main.load_font_size())
main.save_font_size(original_size)
app.open_settings()
frames()
for leftover in list(app.dialogs):
    app.close_dialog(leftover)
r.Rwindow_set_size(app.window, 1000, 760)
frames(4)

# --- the height of a field is that of its text
import rvui
check("three short lines are three rows", rvui.editor_height("أ\nب\nج", 1, 18, 800) == 3 * rvui.LINE_HEIGHT + rvui.EDITOR_PADDING)
check("a field is never under its minimum", rvui.editor_height("", 2, 18, 800) == 2 * rvui.LINE_HEIGHT + rvui.EDITOR_PADDING)
check("or over its maximum", rvui.editor_height("\n" * 50, 2, 6, 800) == 6 * rvui.LINE_HEIGHT + rvui.EDITOR_PADDING)
long_text = "كلمة " * 60
narrow, wide = rvui.wrapped_rows(long_text, 300), rvui.wrapped_rows(long_text, 900)
check("a long text takes more rows in a narrow field", narrow > wide >= 1 and narrow >= 2 * wide - 1, (narrow, wide))
app.reset_blank()
app.add_article()
app.meeting.articles[0].decision = "الموافقة على ترشيح فاحصين واستكمال إجراءات طلب الترقية المقدم من الدكتور وليد بن سعد الحصيني الأستاذ المساعد بقسم الهندسة الكهربائية بكلية الهندسة لرتبة أستاذ مشارك في تخصص القوى الكهربائية حيث أن الملف يحقق الحد الأدنى من الوحدات المطلوبة"
app.build_articles()
frames(10)
until(lambda: False, 0.6)  # the second sizing of the field, once it has its width
box = find("decision-0")
x, y, wbox, hbox = r.Rwidget_get_rect(box)
rows_now = rvui.wrapped_rows(app.meeting.articles[0].decision, wbox)
check("the field of a decision fits its text, with no empty rows under it", abs(hbox - (max(2, rows_now) * rvui.LINE_HEIGHT + rvui.EDITOR_PADDING)) < 1, (hbox, rows_now, wbox))

# --- the look of the controls
check("the look is flat by default", main.load_look() == "flat" and r.Rlook_get() in (r.R_LOOK_RAVEN_DARK, r.R_LOOK_RAVEN_LIGHT))
for chosen, expected in (("glass", (r.R_LOOK_RAVEN_GLASS_DARK, r.R_LOOK_RAVEN_GLASS_LIGHT)), ("native", (r.R_LOOK_NATIVE_DARK, r.R_LOOK_NATIVE_LIGHT)), ("flat", (r.R_LOOK_RAVEN_DARK, r.R_LOOK_RAVEN_LIGHT))):
    main.save_look(chosen)
    app.restyle()
    frames()
    check(f"the {chosen} look is applied", r.Rlook_get() in expected and app.window != r.R_INVALID_ID, r.Rlook_get())
check("a made-up look is refused", main.load_look() == "flat")
try:
    main.save_look("neon")
    check("an unknown look is refused", False)
except ValueError:
    check("an unknown look is refused", True)

# --- undo of what changes the structure
for leftover in list(app.dialogs):
    app.close_dialog(leftover)
frames()
app.reset_blank()
app.add_member()
app.meeting.members[0].name = "عضو"
app.add_article()
app.meeting.articles[0].title = "موضوع"
app.add_article()
frames()
first, second = meeting.articles
app.remove_article(first)
check("a deleted topic is gone at once, without a question", meeting.articles == [second] and not app.dialogs, (len(meeting.articles), app.dialogs))
check("with a message that offers to undo", "حُذف" in r.Rtoast_get_text(app.toast), r.Rtoast_get_text(app.toast))
app.undo()
check("undo brings the topic back where it was, as it was", meeting.articles == [first, second] and first.title == "موضوع", meeting.articles)
app.redo()
check("redo deletes it again", meeting.articles == [second])
app.toast_action(app.toast)  # the button of the message
check("the button of the message undoes it", meeting.articles == [first, second])
app.remove_member(meeting.members[0])
check("a deleted member is gone", not meeting.members)
app.switch_tab(appmodule.ARTICLES); frames()
r.Rwidget_focus(find("add-article")); frames()
key(r.R_KEY_Z, r.R_MOD_CTRL)
check("Ctrl+Z puts the member back", [m.name for m in meeting.members] == ["عضو"], meeting.members)
app.move_article(first, 1)
app.undo()
check("a move is undone", meeting.articles == [first, second])
app.undo(); app.undo(); app.undo(); app.undo(); app.undo()
check("everything can be taken back", not meeting.articles and not meeting.members, (meeting.articles, meeting.members))
app.undo()
check("and nothing more", not app.undo_stack)
app.add_article()
app.reset_blank()
check("a new meeting starts with no history", not app.undo_stack and not app.redo_stack)

# --- underlines while typing, and the menu of a right click
def right_click_before_caret(name):
    """Right click on the word just typed: it is to the right of the caret in Arabic."""
    r.Rwidget_scroll_into_view(find(name))
    frames(30)
    shown, x, y, _w, h = r.Rwindow_get_text_input_rect(app.window)
    r.Rwindow_inject_mouse_move(app.window, x + 12, y + h / 2)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_RIGHT, True)
    r.Rwindow_inject_mouse_button(app.window, r.R_MOUSE_RIGHT, False)
    frames()


def menu_item(name):
    return r.Rtest_find(app.window, name)


def choose(name):
    r.Rtest_click(menu_item(name))
    frames()


# (the question asked when closing is still open)
for card in list(app.dialogs):
    app.close_dialog(card)
frames(30)
app.reset_blank()
app.switch_tab(appmodule.ARTICLES)
app.add_article()
frames(30)
topic = meeting.articles[0]
for field, value in (("body-0", lambda: topic.body), ("title-0", lambda: topic.title)):
    type_into(field, "ذهب، الى")
    right_click_before_caret(field)
    check(f"{field}: right click on a mistake offers corrections", menu_item("spelling.0") != r.R_INVALID_ID)
    if menu_item("spelling.0") != r.R_INVALID_ID:
        choose("spelling.0")
        check(f"{field}: choosing one corrects the text", value() == "ذهب، إلى", value())

r.Rtext_editor_set_text(find("body-0"), "")
type_into("body-0", "القسم، ")
right_click_before_caret("body-0")
check("a correct word before an Arabic comma is not flagged", menu_item("spelling.ignore") == r.R_INVALID_ID)

r.Rtext_editor_set_text(find("body-0"), "")
type_into("body-0", "الشمرريي")
right_click_before_caret("body-0")
check("an unknown name is flagged", menu_item("spelling.learn") != r.R_INVALID_ID)
if menu_item("spelling.learn") != r.R_INVALID_ID:
    choose("spelling.learn")
    check("adding it from the menu writes the personal dictionary", "الشمرريي" in main.load_personal_dict(), main.load_personal_dict())
    right_click_before_caret("body-0")
    check("and it is no longer flagged", menu_item("spelling.learn") == r.R_INVALID_ID)

errors = [m for _t, m, k in app.history if "Error" in m]
check("no handler raised", not errors, errors)
# --- opening a meeting over unsaved changes asks first
other = search_root / "المجلس العلمي" / "1447" / "02" / "المحضر"
app.reset_blank()
meeting.name = "تغيير غير محفوظ"
app.open_after_asking(other)
frames()
check("opening over unsaved changes asks", bool(app.dialogs) and meeting.name == "تغيير غير محفوظ")
click("confirm-ok")
frames()
check("after confirming, the other meeting is open", meeting.name == "المجلس العلمي" and meeting.number_num == "02", (meeting.name, meeting.number_num))
app.open_after_asking(search_root / "المجلس العلمي" / "1447" / "10" / "المحضر")
frames()
check("a clean meeting is replaced without asking", not app.dialogs and meeting.number_num == "10", meeting.number_num)

# --- the settings file is never half written, and one that cannot be read is kept
saved_config = main.CONFIG_FILE.read_text(encoding="utf-8") if main.CONFIG_FILE.exists() else None
main.CONFIG_FILE.write_text("{ not json", encoding="utf-8")
main.save_theme("dark")
broken = list(main.CONFIG_DIR.glob("config.json.broken-*"))
check("a broken settings file is kept aside", len(broken) == 1 and broken[0].read_text(encoding="utf-8") == "{ not json", broken)
check("the new settings are whole and no temporary file stays", main.load_theme() == "dark" and not list(main.CONFIG_DIR.glob("*.tmp")))
for old in broken:
    old.unlink()
if saved_config is None:
    main.CONFIG_FILE.unlink()
else:
    main.CONFIG_FILE.write_text(saved_config, encoding="utf-8")

# --- saving a meeting keeps what it did not write
safe = Path(tempfile.mkdtemp()) / "m"
two = _Meeting(name="ن", number_num="1", academic_year="1", date="1 / 1 / 2026", time_digital="10:00")
two.articles = [Article(title="باق"), Article(title="ذاهب")]
typst_io.write_meeting(two, safe)
(safe / "articles" / "ملاحظات.typ").write_text("// mine", encoding="utf-8")
two.articles.pop()
typst_io.write_meeting(two, safe)
names = sorted(p.name for p in (safe / "articles").iterdir())
check("a file of a topic that is gone is removed", not any("ذاهب" in n for n in names), names)
check("a file put there by hand stays", "ملاحظات.typ" in names, names)
check("no temporary file stays", not list(safe.rglob("*.tmp")))

# --- autosave and recovery
import recovery
app.reset_blank()
app.AUTOSAVE_SECONDS = 0.0
check("a clean meeting keeps no copy", not recovery.RECOVERY_FILE.exists())
meeting.name = "لجنة النسخ"
app.add_article()
meeting.articles[-1].title = "موضوع لم يُحفظ"
meeting.articles[-1].withdrawn = True
meeting.articles[-1].extra = "#let hl(x) = x"
app.autosave()
copy = recovery.load_recovery()
check("unsaved changes are kept in a copy", copy is not None and copy[0].name == "لجنة النسخ" and copy[0].articles[0].title == "موضوع لم يُحفظ", copy)
check("the copy keeps what the app does not show", copy and copy[0].articles[0].withdrawn and copy[0].articles[0].extra == "#let hl(x) = x")
check("no temporary file stays beside the copy", not list(main.CONFIG_DIR.glob("*.tmp")))
app.mark_clean()
check("saving removes the copy", not recovery.RECOVERY_FILE.exists())

recovery.save_recovery(copy[0], None)
app.reset_blank()  # (a new run: nothing is open)
recovery.save_recovery(copy[0], None)
app.recovery_pending = True
app.offer_recovery()
frames()
check("a copy of an earlier run is offered", find("recovery-restore") != r.R_INVALID_ID)
app.autosave()
check("nothing overwrites it while it waits", recovery.load_recovery() is not None and recovery.load_recovery()[0].name == "لجنة النسخ")
click("recovery-restore")
frames()
check("restoring brings the meeting back, still unsaved", meeting.name == "لجنة النسخ" and len(meeting.articles) == 1 and app.is_dirty())
check("the copy is kept until the meeting is saved", recovery.RECOVERY_FILE.exists())

app.mark_clean()
recovery.save_recovery(copy[0], None)
app.reset_blank()
recovery.save_recovery(copy[0], None)
app.recovery_pending = True
app.offer_recovery()
frames()
click("recovery-discard")
frames()
check("ignoring it removes the copy and leaves the meeting alone", not recovery.RECOVERY_FILE.exists() and not meeting.name and not app.recovery_pending)

recovery.save_recovery(_Meeting(), None)
app.recovery_pending = True
app.offer_recovery()
frames()
check("a copy with nothing unsaved is dropped without asking", not app.dialogs and not recovery.RECOVERY_FILE.exists())
recovery.RECOVERY_FILE.write_text("{ broken", encoding="utf-8")
check("a copy that cannot be read is no copy", recovery.load_recovery() is None)
recovery.clear_recovery()
app.AUTOSAVE_SECONDS = 20.0

# --- no council-specific defaults
check("a new topic has no related party", Article().target == "" and _Meeting().approval_text == "")
app.reset_blank()
app.apply_article_template({"name": "قالب بلا جهة", "legal_refs": "", "target": ""})
check("a template without a party gives a topic without one", meeting.articles[-1].target == "", meeting.articles[-1].target)

# --- the new-meeting dialog in a short window with many templates
for number in range(12):
    main.add_meeting_template(f"قالب {number}", committee="ج", academic_year="1", approval_text="", time_digital="", members=[])
r.Rwindow_set_size(app.window, 700, 520)
frames(4)
app._watch_size()
app.new_meeting()
frames(4)
new_card = app.dialogs[-1]
card_rect = r.Rwidget_get_rect(new_card)
cancel_rect = r.Rwidget_get_rect(find("new-cancel"))
check("the new-meeting dialog fits a short window, with its button inside",
      card_rect[3] <= 520 and cancel_rect[1] + cancel_rect[3] <= card_rect[1] + card_rect[3] + 1, (card_rect, cancel_rect))
for leftover in list(app.dialogs):
    app.close_dialog(leftover)
for number in range(12):
    main.remove_meeting_template(f"قالب {number}")
r.Rwindow_set_size(app.window, 1000, 760)
frames(4)

# --- the letters tab
import letters_io
from typst_runner import find_typst

app.reset_blank()
meeting.name, meeting.number, meeting.number_num = "لجنة الخطابات", "التاسعة", "9"
meeting.academic_year, meeting.date, meeting.time_digital = "1448", "1 / 1 / 2027", "10:00"
for title in ("أول", "ثان", "ثالث"):
    meeting.articles.append(Article(title=title, body="نص", decision="الموافقة", legal_refs="- نظام"))
import struct, zlib


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


PNG = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) + _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff")) + _chunk(b"IEND", b"")
picture = Path(tempfile.mkdtemp()) / "sign.png"
picture.write_bytes(PNG)
main.save_signer_name("د. أمين الاختبار")
main.save_signature_image(picture)
meeting.articles[1].withdrawn = True
app.build_articles()
app.switch_tab(appmodule.LETTERS)
frames()
check("the letters tab asks to save first", find("letters-save") != r.R_INVALID_ID)
app.save()
frames()
lfolder = app.loaded_path
check("the meeting is saved for the letters", lfolder is not None and (lfolder / "main.typ").is_file(), lfolder)
check("the secretary's name and picture of the settings go to the meeting folder",
      "د. أمين الاختبار" in (lfolder / "lib" / "constants.typ").read_text(encoding="utf-8") and (lfolder / "lib" / "my-signature.png").read_bytes() == PNG)
check("no name of a person is written in the template", "ناصر" not in (Path(appmodule.__file__).parent / "assets" / "meeting_template" / "lib" / "letters.typ").read_text(encoding="utf-8"))
app.switch_tab(appmodule.LETTERS)
frames()
check("the withdrawn topic has no letters", find("letter-add-hr-1") != r.R_INVALID_ID and find("letter-add-hr-2") != r.R_INVALID_ID and find("letter-add-hr-3") == r.R_INVALID_ID)
click("letter-add-hr-1")
click("letter-add-college-2")
click("letter-add-uni-1")
check("a topic has one letter of each kind: the buttons are gone once they are made", all(find(f"letter-add-{k}-1") == r.R_INVALID_ID for k in ("hr", "uni")) and find("letter-add-college-2") == r.R_INVALID_ID)
import letters_tab
letters_tab.add_letter(app, lfolder, letters_io.topics(lfolder)[0], "hr")
check("and a second one of a kind is refused", len([x for x in letters_io.read_letters(lfolder) if x.kind == "hr"]) == 1)
letters = {x.kind: x for x in letters_io.read_letters(lfolder)}
check("three letters are written", sorted(letters) == ["college", "hr", "uni"], sorted(letters))
check("an office letter starts with the usual office", letters["hr"].recipient == letters_io.DEFAULT_RECIPIENT, letters["hr"].recipient)
check("a letter is named <number>_تبليغ_<recipient>_<title>", letters["hr"].file.name == f"01_تبليغ_{letters_io.DEFAULT_RECIPIENT}_أول.typ" and letters["uni"].file.name == "01_مذكرة_أول.typ", [x.file.name for x in letters.values()])
long_title = " ".join(["عنوان"] * 15 + ["طويل"])
for kind, recipient in (("hr", " ".join(["جهة"] * 12)), ("college", "كلية " + " ".join(["الدراسات"] * 8)), ("uni", "")):
    long_letter = letters_io.Letter(kind, "01_" + long_title, 1, recipient, "")
    long_name = letters_io.scheme_name(long_letter)
    check(f"the name of a long {kind} letter is cut", len(long_name) <= letters_io.MAX_NAME + 4 and len(long_name.encode("utf-8")) <= 210 and long_name.endswith(".typ") and not long_name.endswith("_.typ"), (len(long_name), long_name))
    check(f"and it still starts with the number and the word of its kind ({kind})", long_name.startswith("01_") and ("_مذكرة" if kind == "uni" else "_تبليغ") in long_name, long_name)
check("the decision number is the topic's number in the minutes",
      "[1/  #meeting-number-num / #academic-year]" in letters["hr"].file.read_text(encoding="utf-8")
      and "[2/  #meeting-number-num / #academic-year]" in letters["college"].file.read_text(encoding="utf-8"))
type_combo(f"coauthor-{letters['hr'].file.stem}", "س")
type_combo(f"college-{letters['college'].file.stem}", "الهندسة")
letters = {x.kind: x for x in letters_io.read_letters(lfolder)}
check("what is typed is written to the letter", "س" in letters["hr"].co_author and "الهندسة" in letters["college"].recipient,
      (letters["hr"].co_author, letters["college"].recipient))
# a title that changes renames the file of the topic: the letters follow it
meeting.articles[0].title = "أول معدّل"
app.save()
frames()
moved = {x.kind: x for x in letters_io.read_letters(lfolder)}
check("a letter follows its topic when the title changes", moved["hr"].article.endswith("أول معدّل") and (lfolder / "articles" / f"{moved['hr'].article}.typ").is_file(), moved["hr"].article)
# the third topic goes first: the numbers of the letters change when the PDFs are made
app.move_article(meeting.articles[2], 0)
frames()
if find_typst() is not None:
    app.switch_tab(appmodule.LETTERS)
    click("letters-make")
    check("the PDFs are made", until(lambda: not app.compiling_letters and app.loaded_path == lfolder and not app.compiling, 120))
    after = {x.kind: x for x in letters_io.read_letters(lfolder)}
    check("the numbers follow the order of the minutes", after["hr"].number == 2 and after["college"].number == 1, (after["hr"].number, after["college"].number))
    check("the names follow the recipient and the number", after["college"].file.name == "01_تبليغ_الهندسة_ثالث.typ" and after["hr"].file.name.startswith("02_تبليغ_") and "أول معدّل" in after["hr"].file.name, [x.file.name for x in after.values()])
    check("and so do the PDFs", all(x.file.with_suffix(".pdf").is_file() for x in after.values()) and not list((lfolder / "letters").glob("*.tmp")))
    check("every letter has its PDF", all(x.file.with_suffix(".pdf").is_file() for x in after.values()), [x.file.name for x in after.values()])
    check("the names typed are remembered", "الهندسة" in main.load_known_names("letter_colleges"), main.load_known_names("letter_colleges"))
    app.switch_tab(appmodule.LETTERS)
    click(f"letter-preview-{after['hr'].file.stem}")
    check("the preview of a letter opens", until(lambda: find("letter-preview-view") != r.R_INVALID_ID, 60), app.dialogs)
    check("it is a dialog with its own close button", find("letter-preview-close") != r.R_INVALID_ID)
    click("letter-preview-close")
    frames(10)
    check("and it closes", not app.dialogs)
    real_view = r.Rpdf_is_available
    r.Rpdf_is_available = lambda: 0  # a machine without PDFium: the pages are shown as pictures
    click(f"letter-preview-{after['hr'].file.stem}")
    check("without PDFium the preview shows pictures of the pages", until(lambda: find("letter-preview-view") != r.R_INVALID_ID, 60) and r.Rwidget_get_type(find("letter-preview-view")) == r.R_WIDGET_SCROLL_BOX)
    click("letter-preview-close")
    frames(10)
    r.Rpdf_is_available = real_view
    print("info  PDFium available here:", bool(real_view()))
else:
    print("skip  no typst here: the PDFs of the letters are not made")
# the folder of an older meeting stays as it is: a letter written by hand is read, not rewritten
old = lfolder / "letters" / "تبليغ قديم.typ"
old.write_text(letters_io.render(letters_io.Letter("hr", moved["hr"].article, 1, "مدير", "ع"), False).replace("recipient:", "recipient:"), encoding="utf-8")
check("an older letter is read", any(x.file == old and x.recipient == "مدير" for x in letters_io.read_letters(lfolder)))
kept = letters_io.read_letters(lfolder)
old_letter = next(x for x in kept if x.file == old)
letters_io.sync_name(old_letter, 9)
check("an older letter keeps its name", old.is_file() and old_letter.file == old)
junk = lfolder / "letters" / "ملاحظات.typ"
junk.write_text("= ليس خطاباً\n", encoding="utf-8")
check("a file that is not a letter is left alone", all(x.file != junk for x in letters_io.read_letters(lfolder)) and junk.read_text(encoding="utf-8") == "= ليس خطاباً\n")
app.switch_tab(appmodule.FRONT)


# --- the welcome dialog
check("the welcome dialog has not been seen on a fresh config", not main.load_welcome_seen())
app.open_welcome()
frames()
welcome = find("welcome-pages")
check("the welcome dialog opens, with four pages", welcome != r.R_INVALID_ID and r.Rcarousel_get_page_count(welcome) == 4, r.Rcarousel_get_page_count(welcome) if welcome != r.R_INVALID_ID else None)
check("it starts on the first page, without a Back button", r.Rcarousel_get_page(welcome) == 0 and r.Rwidget_get_visibility(find("welcome-prev")) == r.R_COLLAPSED)
click("welcome-next")
frames(40)
check("Next goes to the second page", r.Rcarousel_get_page(welcome) == 1, r.Rcarousel_get_page(welcome))
click("welcome-next")
frames(40)
type_into("welcome-signer", "x")
check("what is typed on a page is saved at once", main.load_signer_name().endswith("x"), main.load_signer_name())
click("welcome-next")
frames(40)
check("the last page is the fourth", r.Rcarousel_get_page(welcome) == 3, r.Rcarousel_get_page(welcome))
click("welcome-next")
frames(10)
check("Start closes the dialog and it is not shown again", not app.dialogs and main.load_welcome_seen())
main.save_signer_name("")


r.Rshutdown()
print(f"{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
