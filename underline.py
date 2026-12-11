"""Underlines misspelled words while typing: Raven draws them and shows the
corrections on a right click; the words are judged by spell_check (Hunspell)
and the personal dictionary of the settings."""

from __future__ import annotations

import ctypes

import raven as r

import spell_check
from main import CONFIG_FILE, add_to_personal_dict, load_personal_dict

_WORD = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p)
_SUGGEST = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p)
_LEARN = ctypes.CFUNCTYPE(None, ctypes.c_char_p, ctypes.c_void_p)

_personal: tuple[float, set[str]] = (-1.0, set())
_answer = ctypes.create_string_buffer(1)  # the last list of suggestions, read by Raven


def _personal_words() -> set[str]:
    """The personal dictionary, read again when the settings file changed."""
    global _personal
    try:
        changed = CONFIG_FILE.stat().st_mtime_ns
    except OSError:
        changed = 0
    if changed != _personal[0]:
        _personal = (changed, load_personal_dict())
    return _personal[1]


@_WORD
def _check(word, _user):
    text = word.decode("utf-8", "replace")
    return int(text in _personal_words() or spell_check.is_word_correct(text))


@_SUGGEST
def _suggest(word, _user):
    global _answer
    found = spell_check.get_suggestions(word.decode("utf-8", "replace"), 5)
    _answer = ctypes.create_string_buffer("\n".join(found).encode("utf-8"))
    return ctypes.addressof(_answer)


@_LEARN
def _learn(word, _user):
    add_to_personal_dict(word.decode("utf-8", "replace"))


def install() -> None:
    """Call after Rinit."""
    function = r._lib.Rspell_set_checker
    function.argtypes = [_WORD, _SUGGEST, _LEARN, ctypes.c_void_p]
    function.restype = None
    function(_check, _suggest, _learn, None)
    for key, text in (("Raven.SpellIgnore", "تجاهل"), ("Raven.SpellLearn", "إضافة للقاموس الخاص"),
                      ("Raven.SpellNoGuesses", "لا توجد اقتراحات")):
        r.Rlocale_set_text("ar", key, text)
