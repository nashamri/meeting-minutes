"""The dialogs of the settings, and of the settings file as text."""

from __future__ import annotations

import json
from pathlib import Path

import raven as r

import rvui as ui
from main import (
    DEFAULT_FONT_SIZE,
    DEFAULT_TITLE_SIZE,
    FONT_LABELS,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    UI_FONTS,
    _load_config,
    _save_config,
    load_font,
    load_font_size,
    load_look,
    load_meetings_root,
    load_signature_image,
    load_signer_name,
    load_title_font,
    load_title_size,
    load_ui_font,
    save_font,
    save_font_size,
    save_look,
    save_meetings_root,
    save_signature_image,
    save_signer_name,
    save_title_font,
    save_title_size,
    save_ui_font,
)
from letters_io import SIGNATURE_SUFFIXES


def open_settings_dialog(app) -> None:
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
    signer = ui.text_input(load_signer_name(), fill=1, placeholder="مثال: د. فلان بن فلان", name="settings-signer")
    signature = ui.text_input(str(load_signature_image() or ""), fill=1, placeholder="لا توجد صورة", name="settings-signature")

    def browse_signature():
        current = Path(r.Rtext_input_get_text(signature) or str(Path.home()))
        chosen = app.choose_file(current if current.is_dir() else current.parent, "صورة التوقيع")
        if chosen is not None:
            r.Rtext_input_set_text(signature, str(chosen))

    def browse():
        chosen = app.choose_folder(Path(r.Rtext_input_get_text(root) or str(Path.home())))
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
            app.notify("الرجاء إدخال مسار صالح.", "negative")
            return
        picture = r.Rtext_input_get_text(signature).strip()
        if picture and (Path(picture).suffix.lower() not in SIGNATURE_SUFFIXES or not Path(picture).expanduser().is_file()):
            app.notify("صورة التوقيع: اختر ملف صورة موجوداً (png أو jpg أو svg).", "negative")
            return
        save_meetings_root(new_root)
        save_signer_name(r.Rtext_input_get_text(signer))
        save_signature_image(picture)
        save_font(state["font"])
        save_title_font(state["title_font"])
        save_font_size(clamp(body_size, DEFAULT_FONT_SIZE))
        save_title_size(clamp(title_size, DEFAULT_TITLE_SIZE))
        look_changed = state["look"] != load_look() or state["ui_font"] != load_ui_font()
        save_ui_font(state["ui_font"])
        save_look(state["look"])
        app.notify("تم حفظ الإعدادات.", "positive")
        app.close_dialog(card)
        if look_changed:
            ui.post(app.restyle)

    config = Path(app.info["config_path"])
    # the fields scroll when the window is too short for them; the buttons stay in view
    fields = ui.vbox(
        app.muted("مجلد الاجتماعات"),
        ui.hbox(root, ui.button("", browse, icon_name="open", style="flat", tooltip="تصفّح")),
        app.muted("الموقع الافتراضي لحفظ المحاضر الجديدة. لن تُنقل المحاضر الموجودة."),
        app.muted("اسم أمين المجلس العلمي (يُكتب تحت التوقيع في الخطابات)"),
        signer,
        app.muted("صورة التوقيع"),
        ui.hbox(signature, ui.button("", browse_signature, icon_name="open", style="flat", tooltip="اختيار صورة"),
                ui.button("", lambda: r.Rtext_input_set_text(signature, ""), icon_name="close", style="flat", tooltip="إزالة")),
        app.muted("تُنسخ الصورة إلى مجلد كل اجتماع عند حفظه، وتُستعمل في الخطابات. الاسم والصورة اختياريان."),
        app.muted("المظهر"),
        ui.combo(list(looks.values()), looks[state["look"]], lambda t: state.update(look=look_keys.get(t, state["look"])), name="settings-look"),
        app.muted("مسطّح: بسيط وكثيف للعمل. زجاجي: أزرار وحقول شفافة مستديرة. حسب النظام: مظهر ويندوز أو ماك أو جنوم."),
        app.muted("خط الواجهة"),
        ui.combo(list(ui_font_labels.values()), ui_font_labels[state["ui_font"]], lambda t: state.update(ui_font=ui_font_keys.get(t, state["ui_font"])), name="settings-ui-font"),
        app.muted("خط النص"), body_row,
        app.muted("خط عناوين المواضيع"), title_row,
        app.muted("تُطبَّق الخطوط والأحجام عند حفظ المحضر التالي."),
        app.muted("ملف الإعدادات"),
        ui.hbox(
            ui.label(str(config), size=12, fill=1, wrap=True),
            ui.button("", lambda: config_editor(app), icon_name="edit", style="flat", tooltip="تحرير داخل التطبيق", name="edit-config"),
            ui.button("", lambda: app.open_external(config), icon_name="external-link", style="flat", tooltip="فتح في المحرر الافتراضي"),
        ),
        spacing=10,
    )
    card = app.dialog(
        "الإعدادات",
        ui.scroll(fields, fill=1),
        app.buttons_row(ui.button("إلغاء", lambda: app.close_dialog(card), style="flat"),
                        ui.button("حفظ", save, style="primary", name="settings-save")),
        width=580, height=min(820, app.window_size()[1] - 60),
    )

def config_editor(app) -> None:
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
            app.notify(message, "negative")
            return
        try:
            _save_config(parsed)
        except OSError as exc:
            app.notify(f"تعذّر الحفظ: {exc}", "negative")
            return
        app.notify("تم حفظ الإعدادات.", "positive")
        app.close_dialog(card)

    width, height = app.window_size()
    card = app.dialog(
        "تحرير ملف الإعدادات",
        app.muted("صيغة JSON. يمكنك إضافة أو إزالة أو تعديل أي مفتاح. سيُتحقق من صحة الصيغة قبل الحفظ."),
        ui.editor(state["text"], changed, language="JSON", grow=False, fill=1, name="config-text"),
        status,
        app.buttons_row(ui.button("إلغاء", lambda: app.close_dialog(card), style="flat"),
                         ui.button("حفظ", save, style="primary")),
        width=width - 60, height=height - 60,
    )
    changed(state["text"])

