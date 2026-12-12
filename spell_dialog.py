"""The dialog that checks the spelling of a topic, and lists what is wrong with suggestions."""

from __future__ import annotations

import threading

import raven as r

import rvui as ui
from main import add_to_personal_dict, load_personal_dict
from models import Article


def checker():
    """The spell checker, imported when first used."""
    import spell_check

    return spell_check


def open_spell_dialog(app, article: Article) -> None:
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
        ui.add(box, app.muted(f"عدد المشاكل: {len(issues)}"))
        for number, issue in enumerate(issues[:100]):
            found = r.Rwidget_create(r.R_WIDGET_WRAP_BOX)
            r.Rslot_set_fill(found, 1.0)
            if issue.word in suggestions:
                for choice, suggestion in enumerate(suggestions[issue.word]):
                    ui.add(found, ui.button(suggestion, lambda s=suggestion, i=issue: apply(s, i), style="flat",
                                            name=f"suggestion-{choice}"))
                if not suggestions[issue.word]:
                    ui.add(found, app.muted("لا توجد اقتراحات"))
            elif state["word"] == issue.word:
                ui.add(found, app.muted("جارٍ البحث..."))
            else:
                ui.add(found, ui.button("اقتراحات", lambda i=issue: suggest(i), icon_name="search", style="flat", name=f"suggest-{number}"))
            ui.add(box, ui.hbox(
                ui.label(issue.word, bold=True, bold_font=app.bold, width=130),
                found,
                ui.button("", lambda w=issue.word: add_word(w), icon_name="add", style="flat", tooltip="إضافة للقاموس الخاص"),
                ui.button("تجاهل", lambda w=issue.word: ignore(w), style="flat"),
            ))

    def run():
        state["loading"] = True
        render()
        body, skip = article.body or "", ignored | personal

        def work():
            spell = checker()
            if not spell.is_available():
                ui.post(app.no_dictionary)
                return
            issues = spell.check_text(body, skip)
            ui.post(lambda: finished(issues))

        threading.Thread(target=work, daemon=True).start()

    def finished(issues):
        state.update(issues=issues, loading=False)
        app.check_status[id(article)] = len(issues)
        render()

    def suggest(issue):
        state["word"] = issue.word
        render()

        def work():
            found = checker().get_suggestions(issue.word, 5)
            ui.post(lambda: got(found))

        def got(found):
            suggestions[issue.word] = found
            state["word"] = None
            render()

        threading.Thread(target=work, daemon=True).start()

    def drop(words_gone):
        state["issues"] = words_gone
        app.check_status[id(article)] = len(words_gone)
        render()

    def apply(suggestion, issue):
        body = article.body or ""
        if not (0 <= issue.start <= len(body) and body[issue.start:issue.end] == issue.word):
            app.notify("تغيّر النص. أعد الفحص.", "warning")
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
        app.notify(f"أُضيف للقاموس: {word}", "positive", 2)

    card = app.dialog(
        "التدقيق الإملائي",
        ui.scroll(box, fill=1),
        app.buttons_row(ui.button("إعادة الفحص", run, icon_name="refresh", style="flat"),
                         ui.button("إغلاق", lambda: app.close_dialog(card), style="primary")),
        width=640, height=min(520, app.window_size()[1] - 60),
        # the list shows the new colors and the corrected text
        on_closed=app.build_articles,
    )
    run()

