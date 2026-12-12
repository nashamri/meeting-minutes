"""The dialog that searches the topics of all the meetings, with the results grouped by meeting."""

from __future__ import annotations

import threading

import raven as r

import logic
import rvui as ui
from main import load_meetings_root
from tabs import ARTICLES


def open_search_dialog(app) -> None:
    """Searches the topics of all the meetings: the results are grouped by meeting, with the matches in bold."""
    results = ui.vbox(spacing=6)
    summary = app.muted("")

    def open_meeting(path, index=None):
        app.close_dialog(card)
        # another meeting is loaded from disk (after asking, if the open one has unsaved edits)
        if str(path) != "." and path != app.loaded_path:
            if app.is_dirty():
                app.confirm("تغييرات غير محفوظة", "يوجد اجتماع بتغييرات غير محفوظة. سيُستبدل بالاجتماع الذي ستفتحه. هل تريد المتابعة؟",
                             "فتح دون حفظ", lambda: show(path, index, load=True))
                return
            show(path, index, load=True)
            return
        show(path, index, load=False)

    def show(path, index, load):
        if load and not app.open_meeting_at(path):
            return
        if app.filter_open and app.filter_text:
            app.filter_text = ""
            app.build_articles()
        app.switch_tab(ARTICLES)
        if index is not None and index < len(app.meeting.articles):
            article = app.meeting.articles[index]
            app.toggle_article(article, True)
            ui.post(lambda: r.Rwidget_scroll_into_view(app.rows[id(article)]["card"]))

    def hit_row(hit, number):
        pieces = list(hit.pieces) or [(hit.snippet, False)]
        if len(pieces) > 9:
            pieces = pieces[:9] + [("…", False)]
        snippet = [app.muted(f"{hit.field_label}:\u00a0", size=13)]
        for text, match in pieces:
            # a space at the end of a piece would be dropped by its label: a fixed one is kept
            text = (("\u00a0" if text[:1] == " " else "") + text.strip() + ("\u00a0" if text[-1:] == " " else ""))
            snippet.append(ui.label(text, size=13, bold=match, bold_font=app.bold,
                                    role=r.R_COLOR_ACCENT if match else r.R_COLOR_TEXT_PLACEHOLDER))
        badge = ui.border(ui.label(str(hit.article_index + 1), bold=True, bold_font=app.bold, role=r.R_COLOR_ACCENT,
                                   halign=r.R_HALIGN_CENTER),
                          padding=(6, 2, 6, 2), radius=7, background=(*ui.color(r.R_COLOR_ACCENT)[:3], 0.16),
                          valign=r.R_VALIGN_TOP, width=34)
        title = ui.label(hit.article_title.replace("\n", " "), bold=True, bold_font=app.bold, wrap=True, fill=1)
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
                    ui.hbox(ui.label(hit.meeting_label, bold=True, bold_font=app.bold),
                            app.muted(f"({counts[current]})"), ui.spacer(),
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
    card = app.dialog(
        "بحث في الاجتماعات",
        ui.hbox(field, ui.button("بحث", run, icon_name="search", style="primary", name="search-run")),
        summary, ui.scroll(results, fill=1),
        app.buttons_row(ui.button("إغلاق", lambda: app.close_dialog(card), style="primary")),
        width=900, height=app.window_size()[1] - 80,
    )
    render(None)
    r.Rwidget_focus(field)

