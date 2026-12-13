"""The welcome dialog: four pages (what the app is, where the meetings are kept, the letters' signature, the look),
shown the first time the app starts and from the menu after that."""

from __future__ import annotations

from pathlib import Path

import raven as r

import rvui as ui
from letters_io import SIGNATURE_SUFFIXES
from main import (
    FONT_LABELS,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    UI_FONTS,
    load_font,
    load_font_size,
    load_look,
    load_meetings_root,
    load_signature_image,
    load_signer_name,
    load_ui_font,
    save_font,
    save_font_size,
    save_look,
    save_meetings_root,
    save_signature_image,
    save_signer_name,
    save_ui_font,
    save_welcome_seen,
)

PAGES = 4


def open_welcome_dialog(app) -> None:
    state = {"page": 0, "restyle": False}
    labels = list(FONT_LABELS.values())
    keys = {label: key for key, label in FONT_LABELS.items()}
    ui_font_labels = {key: spec[0] for key, spec in UI_FONTS.items()}
    ui_font_keys = {label: key for key, label in ui_font_labels.items()}
    looks = {"flat": "مسطّح", "glass": "زجاجي", "native": "حسب النظام"}
    look_keys = {text: key for key, text in looks.items()}

    def text(value, **kw):
        return ui.label(value, wrap=True, **kw)

    def point(icon_name, heading, body):
        return ui.hbox(
            ui.icon(icon_name, size=22, role=r.R_COLOR_ACCENT, valign=r.R_VALIGN_TOP),
            ui.vbox(ui.label(heading, bold=True, bold_font=app.bold), app.muted(body), spacing=2, fill=1),
            spacing=12,
        )

    def page(*children):
        return ui.scroll(ui.vbox(*children, spacing=14, pad=(4, 4, 4, 4)), fill=1)

    # 1. what the app is
    intro = page(
        ui.label("مرحباً بك في محاضر الاجتماعات", size=21, bold=True, bold_font=app.bold),
        text("اكتب محضر الاجتماع بالعربية، وصدّره ملف PDF جاهزاً، ثم جهّز خطابات القرارات."),
        point("file", "المواضيع", "لكل موضوع نصّه وقراره والجهة ذات العلاقة، ويُدقَّق إملائياً."),
        point("mail", "الخطابات", "تبليغات ومذكرات تُكتب من قرارات المحضر وتُصدَّر PDF."),
        point("search", "لوحة الأوامر", "اضغط Ctrl+Shift+P وابحث عن أي أمر: حفظ، تصدير PDF، الإعدادات، أو الانتقال بين التبويبات."),
    )

    # 2. where the meetings are kept
    def set_root(value):
        if value.strip():
            save_meetings_root(value.strip())

    root = ui.text_input(str(load_meetings_root()), set_root, fill=1, name="welcome-root")

    def browse_root():
        chosen = app.choose_folder(Path(r.Rtext_input_get_text(root) or str(Path.home())))
        if chosen is not None:
            r.Rtext_input_set_text(root, str(chosen))
            set_root(str(chosen))

    config = Path(app.info["config_path"])
    where = page(
        app.title("أين تُحفظ الاجتماعات؟", 18),
        text("كل اجتماع مجلد من ملفات Typst، يمكن فتحها وتعديلها بيدك في أي وقت."),
        ui.label("مجلد الاجتماعات", bold=True, bold_font=app.bold),
        ui.hbox(root, ui.button("", browse_root, icon_name="open", style="flat", tooltip="تصفّح")),
        app.muted("تُحفظ المحاضر الجديدة هنا: المجلس ثم السنة ثم رقم الجلسة. لن تُنقل المحاضر الموجودة."),
        ui.label("ملف الإعدادات", bold=True, bold_font=app.bold),
        ui.hbox(ui.label(str(config), size=12, fill=1, wrap=True),
                ui.button("", lambda: app.open_external(config), icon_name="external-link", style="flat", tooltip="فتح")),
    )

    # 3. the signature of the letters
    signer = ui.text_input(load_signer_name(), save_signer_name, placeholder="د. ملاك العمري", fill=1, name="welcome-signer")

    def set_signature(value):
        value = value.strip()
        if not value:
            save_signature_image("")
        elif Path(value).suffix.lower() in SIGNATURE_SUFFIXES and Path(value).expanduser().is_file():
            save_signature_image(value)

    signature = ui.text_input(str(load_signature_image() or ""), set_signature, placeholder="لا توجد صورة", fill=1, name="welcome-signature")

    def browse_signature():
        current = Path(r.Rtext_input_get_text(signature) or str(Path.home()))
        chosen = app.choose_file(current if current.is_dir() else current.parent, "صورة التوقيع")
        if chosen is not None:
            r.Rtext_input_set_text(signature, str(chosen))
            set_signature(str(chosen))

    letters = page(
        app.title("توقيع الخطابات", 18),
        text("يظهر اسم أمين المجلس وصورة توقيعه أسفل كل خطاب. كلاهما اختياري، ويمكن تغييرهما لاحقاً من الإعدادات."),
        ui.label("اسم أمين المجلس العلمي", bold=True, bold_font=app.bold),
        signer,
        ui.label("صورة التوقيع", bold=True, bold_font=app.bold),
        ui.hbox(signature, ui.button("", browse_signature, icon_name="open", style="flat", tooltip="اختيار صورة"),
                ui.button("", lambda: (r.Rtext_input_set_text(signature, ""), set_signature("")), icon_name="close", style="flat", tooltip="إزالة")),
    )

    # 4. the look and the text font
    def set_look(value):
        if look_keys.get(value, load_look()) != load_look():
            save_look(look_keys[value])
            state["restyle"] = True

    def set_ui_font(value):
        if ui_font_keys.get(value, load_ui_font()) != load_ui_font():
            save_ui_font(ui_font_keys[value])
            state["restyle"] = True

    size = ui.spin(load_font_size(), MIN_FONT_SIZE, MAX_FONT_SIZE, lambda v: save_font_size(int(v)), width=96)
    look = page(
        app.title("المظهر والخطوط", 18),
        ui.label("نمط الواجهة", bold=True, bold_font=app.bold),
        ui.combo(list(looks.values()), looks[load_look()], set_look, name="welcome-look"),
        app.muted("مسطّح: بسيط وكثيف للعمل. زجاجي: أزرار وحقول شفافة مستديرة. حسب النظام: مظهر ويندوز أو ماك أو جنوم."),
        ui.label("خط الواجهة", bold=True, bold_font=app.bold),
        ui.combo(list(ui_font_labels.values()), ui_font_labels[load_ui_font()], set_ui_font, name="welcome-ui-font"),
        ui.label("خط نص المحضر وحجمه", bold=True, bold_font=app.bold),
        ui.hbox(ui.combo(labels, FONT_LABELS[load_font()], lambda v: save_font(keys.get(v, load_font())), fill=1), size),
        app.muted("يُطبَّق خط المحضر وحجمه عند حفظ المحضر التالي. بقية الإعدادات في «الإعدادات»."),
    )

    carousel = None

    def refresh():
        last = state["page"] == PAGES - 1
        r.Rbutton_set_text(next_button, "ابدأ" if last else "التالي")
        r.Rwidget_set_visibility(previous_button, r.R_COLLAPSED if state["page"] == 0 else r.R_VISIBLE)
        r.Rwidget_set_visibility(skip_button, r.R_COLLAPSED if last else r.R_VISIBLE)

    def moved(index):
        state["page"] = index
        refresh()

    def go(delta):
        target = max(0, min(PAGES - 1, state["page"] + delta))
        r.Rcarousel_set_page(carousel, target, True)
        moved(target)

    def finish():
        app.close_dialog(card)

    next_button = ui.button("التالي", lambda: finish() if state["page"] == PAGES - 1 else go(1), style="primary", name="welcome-next")
    previous_button = ui.button("السابق", lambda: go(-1), style="flat", name="welcome-prev")
    skip_button = ui.button("تخطي", finish, style="flat", name="welcome-skip")
    carousel = ui.carousel([intro, where, letters, look], moved, fill=1, name="welcome-pages")
    r.Rcarousel_set_indicators_visible(carousel, True)

    def closed():
        save_welcome_seen(True)
        if state["restyle"]:
            ui.post(app.restyle)

    card = app.dialog(
        "", carousel,
        ui.hbox(previous_button, ui.spacer(), skip_button, next_button, spacing=8),
        width=560, height=min(600, app.window_size()[1] - 60), on_closed=closed,
    )
    refresh()
