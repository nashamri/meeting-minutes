"""A thin layer over Raven's Python binding.

The binding keeps every callback it is given alive for good, and this app
rebuilds lists all the time. So there is one C callback per kind of event, and
the Python function of each widget lives in a dictionary that is pruned.
"""

from __future__ import annotations

import queue
import traceback

import raven as r

_handlers: dict[tuple[str, int], object] = {}
_tasks: "queue.Queue" = queue.Queue()
on_error = None  # set by the app: called with a text when a handler raises


def _call(kind: str, key: int, *args):
    function = _handlers.get((kind, key))
    if function is None:
        return None
    try:
        return function(*args)
    except Exception as exc:  # an error in a handler must not end the app
        traceback.print_exc()
        if on_error is not None:
            on_error(f"{type(exc).__name__}: {exc}")
        return None


def _text(value: bytes | None) -> str:
    return (value or b"").decode("utf-8", "replace")


_click_cb = r.RButtonClickedCallback(lambda w, u: _call("click", w))
_input_cb = r.RTextChangedCallback(lambda w, t, u: _call("change", w, _text(t)))
_commit_cb = r.RTextChangedCallback(lambda w, t, u: _call("commit", w, _text(t)))
_editor_cb = r.RTextEditorChangedCallback(lambda w, u: _call("change", w, r.Rtext_editor_get_text(w)))
_combo_cb = r.RComboBoxChangedCallback(lambda w, i, u: _call("change", w, r.Rcombo_box_get_text(w) or ""))
_combo_text_cb = r.RComboBoxTextCallback(lambda w, t, u: _call("change", w, _text(t)))
_date_cb = r.RDateChangedCallback(lambda w, y, m, d, u: _call("change", w, y, m, d))
_time_cb = r.RTimeChangedCallback(lambda w, h, m, s, u: _call("change", w, h, m))
_event_cb = r.RWidgetEventCallback(lambda w, e, u: int(bool(_call("event", w, e.contents))))
_drop_cb = r.RDropCallback(lambda w, e, u: int(bool(_call("drop", w, e.contents))))
_closed_cb = r.RDialogClosedCallback(lambda w, result, u: _call("closed", w, result))


def prune() -> None:
    """Forgets the functions of the widgets that are gone."""
    for key in [k for k in _handlers if not r.Rwidget_is_valid(k[1])]:
        del _handlers[key]


# --- work from other threads -------------------------------------------------


def _drain(_user) -> None:
    while True:
        try:
            function = _tasks.get_nowait()
        except queue.Empty:
            return
        try:
            function()
        except Exception as exc:
            traceback.print_exc()
            if on_error is not None:
                on_error(f"{type(exc).__name__}: {exc}")


_task_cb = r.RTaskCallback(_drain)


def post(function) -> None:
    """Runs a function on the interface thread. May be called from any thread."""
    _tasks.put(function)
    r.Rtask_post(_task_cb)


# --- widgets -----------------------------------------------------------------


def _place(widget, *, fill=None, pad=None, halign=None, valign=None, width=-1, height=-1, tooltip=None, name=None):
    if fill is not None:
        r.Rslot_set_fill(widget, float(fill))
    if pad is not None:
        values = (pad,) * 4 if isinstance(pad, (int, float)) else pad
        r.Rslot_set_padding(widget, *map(float, values))
    if halign is not None:
        r.Rslot_set_halign(widget, halign)
    if valign is not None:
        r.Rslot_set_valign(widget, valign)
    if width >= 0 or height >= 0:
        r.Rwidget_set_size(widget, float(width), float(height))
    if tooltip:
        r.Rwidget_set_tooltip(widget, tooltip)
    if name:
        r.Rwidget_set_name(widget, name)
    return widget


def _box(kind, children, spacing, kw):
    box = r.Rwidget_create(kind)
    r.Rpanel_set_spacing(box, float(spacing))
    for child in children:
        if child is not None:
            r.Rwidget_add_child(box, child)
    return _place(box, **kw)


def vbox(*children, spacing=8, **kw):
    return _box(r.R_WIDGET_VBOX, children, spacing, kw)


def hbox(*children, spacing=8, **kw):
    return _box(r.R_WIDGET_HBOX, children, spacing, kw)


def add(parent, child):
    return r.Rwidget_add_child(parent, child)


def clear(widget) -> None:
    for index in reversed(range(r.Rwidget_get_child_count(widget))):
        r.Rwidget_destroy(r.Rwidget_get_child(widget, index))


def spacer(**kw):
    kw.setdefault("fill", 1)
    return _place(r.Rwidget_create(r.R_WIDGET_SPACER), **kw)


def separator(**kw):
    return _place(r.Rwidget_create(r.R_WIDGET_SEPARATOR), **kw)


def color(role) -> tuple[float, float, float, float]:
    return r.Rtheme_get_color(role)


def label(text="", *, size=None, bold=None, role=None, wrap=False, bold_font=None, **kw):
    widget = r.Rlabel_create(text)
    if size:
        r.Rlabel_set_text_size(widget, float(size))
    if bold and bold_font is not None:
        r.Rlabel_set_font(widget, bold_font)
    if role is not None:
        r.Rlabel_set_color(widget, *color(role))
    if wrap:
        r.Rlabel_set_wrap(widget, True)
    kw.setdefault("valign", r.R_VALIGN_CENTER)
    return _place(widget, **kw)


def icon(name, *, size=18, role=None, **kw):
    widget = r.Rwidget_create(r.R_WIDGET_IMAGE)
    r.Rimage_set_texture(widget, r.Ricon_get(name))
    if role is None:
        r.Rimage_set_tint_text(widget, True)
    else:
        r.Rimage_set_tint_color(widget, *color(role))
    r.Rimage_set_stretch(widget, r.R_STRETCH_FIT)
    kw.setdefault("valign", r.R_VALIGN_CENTER)
    kw.setdefault("halign", r.R_HALIGN_CENTER)
    return _place(widget, width=size, height=size, **kw)


def button(text="", on_click=None, *, icon_name=None, style="default", align="center", **kw):
    """align: where the icon and the text of a button with both sit: "center", or "start" (the right in Arabic)."""
    widget = r.Rwidget_create(r.R_WIDGET_BUTTON)
    if icon_name and text:
        placed = r.R_HALIGN_LEFT if align == "start" else r.R_HALIGN_CENTER  # (left is the start: it turns with the direction)
        add(widget, hbox(icon(icon_name, size=16), label(text), spacing=6, halign=placed, valign=r.R_VALIGN_CENTER))
    elif icon_name:
        add(widget, icon(icon_name))
    else:
        r.Rbutton_set_text(widget, text)
    r.Rbutton_set_style(widget, {"default": r.R_BUTTON_DEFAULT, "primary": r.R_BUTTON_PRIMARY, "flat": r.R_BUTTON_FLAT}[style])
    if on_click is not None:
        _handlers[("click", widget)] = lambda: on_click()
        r.Rbutton_set_clicked_callback(widget, _click_cb)
    kw.setdefault("valign", r.R_VALIGN_CENTER)
    return _place(widget, **kw)


def text_input(value="", on_change=None, *, placeholder=None, on_commit=None, spell=False, **kw):
    widget = r.Rwidget_create(r.R_WIDGET_TEXT_INPUT)
    if spell:
        r.Rtext_input_set_spell_check(widget, True)
    r.Rtext_input_set_text(widget, value or "")
    if placeholder:
        r.Rtext_input_set_placeholder(widget, placeholder)
    if on_change is not None:
        _handlers[("change", widget)] = on_change
        r.Rtext_input_set_changed_callback(widget, _input_cb)
    if on_commit is not None:
        _handlers[("commit", widget)] = on_commit
        r.Rtext_input_set_committed_callback(widget, _commit_cb)
    return _place(widget, **kw)


def editor_height(text: str, min_rows: int, max_rows: int, chars_per_row: int) -> float:
    rows = sum(max(1, -(-len(line) // chars_per_row)) for line in (text or "").split("\n"))
    return max(min_rows, min(max_rows, rows)) * 27.0 + 16.0


def editor(value="", on_change=None, *, min_rows=2, max_rows=18, chars_per_row=90, language=None, code=False, grow=True, **kw):
    """A multi-line field. It grows with its text, up to max_rows."""
    widget = r.Rwidget_create(r.R_WIDGET_TEXT_EDITOR)
    r.Rtext_editor_set_line_numbers(widget, False)
    r.Rtext_editor_set_word_wrap(widget, True)
    r.Rtext_editor_set_find_bar(widget, False)
    r.Rtext_editor_set_folding(widget, False)
    r.Rtext_editor_set_completion(widget, False)
    r.Rtext_editor_set_auto_pairs(widget, False)
    if language or code:
        if language:
            r.Rtext_editor_set_language(widget, language)
        r.Rwidget_set_direction(widget, r.R_DIRECTION_LTR)
    else:
        # the interface font: the editor's own default is a fixed-width one
        r.Rtext_editor_set_font(widget, r.Rtheme_get_font(), 15.0)
        r.Rtext_editor_set_spell_check(widget, True)
    r.Rtext_editor_set_text(widget, value or "")

    def changed(text):
        if grow:
            r.Rwidget_set_size(widget, -1.0, editor_height(text, min_rows, max_rows, chars_per_row))
        if on_change is not None:
            on_change(text)

    _handlers[("change", widget)] = changed
    r.Rtext_editor_set_changed_callback(widget, _editor_cb)
    if grow:
        kw["height"] = editor_height(value, min_rows, max_rows, chars_per_row)
    return _place(widget, **kw)


def combo(options, value="", on_change=None, *, editable=False, **kw):
    widget = r.Rwidget_create(r.R_WIDGET_COMBO_BOX)
    options = list(options)
    if not editable and value and value not in options:
        options.append(value)  # a value written by hand in an older meeting is kept
    for option in options:
        r.Rcombo_box_add_item(widget, option)
    if editable:
        r.Rcombo_box_set_editable(widget, True)
        r.Rcombo_box_set_text(widget, value or "")
    elif value in options:
        r.Rcombo_box_set_selected(widget, options.index(value))
    if on_change is not None:
        _handlers[("change", widget)] = on_change
        r.Rcombo_box_set_changed_callback(widget, _combo_cb)
        if editable:
            r.Rcombo_box_set_text_changed_callback(widget, _combo_text_cb)
    return _place(widget, **kw)


def date_picker(on_change, date=None, **kw):
    widget = r.Rwidget_create(r.R_WIDGET_DATE_PICKER)
    if date:
        r.Rdate_picker_set_date(widget, *date)
    _handlers[("change", widget)] = on_change
    r.Rdate_picker_set_changed_callback(widget, _date_cb)
    return _place(widget, **kw)


def time_picker(on_change, time=None, **kw):
    widget = r.Rwidget_create(r.R_WIDGET_TIME_PICKER)
    if time:
        r.Rtime_picker_set_time(widget, time[0], time[1], 0)
    _handlers[("change", widget)] = on_change
    r.Rtime_picker_set_changed_callback(widget, _time_cb)
    return _place(widget, **kw)


def border(child, *, padding=0, background=None, radius=8, outline=None, **kw):
    widget = r.Rwidget_create(r.R_WIDGET_BORDER)
    values = (padding,) * 4 if isinstance(padding, (int, float)) else padding
    r.Rborder_set_padding(widget, *map(float, values))
    r.Rborder_set_background(widget, *(background or (0.0, 0.0, 0.0, 0.0)))
    r.Rborder_set_corner_radius(widget, *(float(radius),) * 4)
    if outline:
        r.Rborder_set_outline(widget, 1.0, *outline)
    add(widget, child)
    return _place(widget, **kw)


def scroll(child, **kw):
    widget = r.Rwidget_create(r.R_WIDGET_SCROLL_BOX)
    add(widget, child)
    return _place(widget, **kw)


def grid(**kw):
    widget = r.Rwidget_create(r.R_WIDGET_GRID)
    r.Rpanel_set_spacing(widget, 8.0)
    return _place(widget, **kw)


def cell(parent, child, column, row, span=1):
    add(parent, child)
    r.Rslot_set_grid(child, column, row)
    if span > 1:
        r.Rslot_set_grid_span(child, span, 1)
    return child


def on_event(widget, function) -> None:
    """function(event) sees the input of a widget first; True consumes it."""
    _handlers[("event", widget)] = function
    r.Rwidget_set_event_callback(widget, _event_cb)


def on_drop(widget, function) -> None:
    _handlers[("drop", widget)] = function
    r.Rwidget_set_drop_callback(widget, _drop_cb)


def open_dialog(window, content, on_closed=None) -> None:
    def closed(result):
        if on_closed is not None:
            on_closed(result)
        prune()

    _handlers[("closed", content)] = closed
    r.Rdialog_open(window, content, _closed_cb)


def open_popup(window, content, x, y) -> None:
    def closed(_result):
        # the application owns the content of a popup
        if r.Rwidget_is_valid(content):
            r.Rwidget_destroy(content)
        prune()

    _handlers[("closed", content)] = closed
    r.Rpopup_open(window, content, float(x), float(y), _closed_cb)
