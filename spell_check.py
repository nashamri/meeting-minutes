"""Arabic spell check with the Hunspell library and `assets/dictionaries/ar.{aff,dic}`.

The dictionary says which words are spelled correctly, its affix rules covering
the prefixes and suffixes, and gives the suggestions. The library is the one
shipped beside this file (Windows package), the one named by HUNSPELL_LIBRARY
(the Nix shell), or the one of the system.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import sys
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# Runs of Arabic-block characters. The block also holds punctuation, digits and
# signs, which are trimmed from the ends of each run.
_ARABIC_WORD_RE = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿ]+")

_ROOT = Path(__file__).resolve().parent
_DICTIONARY = _ROOT / "assets" / "dictionaries" / "ar"

_lock = threading.Lock()  # a Hunspell object is used by one thread at a time
_checker = None


def _trim_to_word_chars(s: str) -> tuple[int, int]:
    """(start, end) such that s[start:end] begins and ends with a letter or a mark."""
    start, end = 0, len(s)
    while start < end and unicodedata.category(s[start])[0] not in ("L", "M"):
        start += 1
    while end > start and unicodedata.category(s[end - 1])[0] not in ("L", "M"):
        end -= 1
    return start, end


def _library() -> ctypes.CDLL:
    candidates = [os.environ.get("HUNSPELL_LIBRARY"), str(_ROOT / "hunspell.dll"), str(_ROOT / "libhunspell.so"), str(_ROOT / "libhunspell.dylib"),
                  ctypes.util.find_library("hunspell"), ctypes.util.find_library("hunspell-1.7")]
    for candidate in candidates:
        if candidate:
            try:
                return ctypes.CDLL(candidate)
            except OSError:
                continue
    raise OSError("the Hunspell library was not found")


def _path(path: Path) -> bytes:
    if sys.platform == "win32":
        # the prefix makes Hunspell read the path as UTF-8: Arabic folder names open
        return ("\\\\?\\" + str(path.resolve())).encode("utf-8")
    return os.fsencode(path)


class _Hunspell:
    def __init__(self) -> None:
        aff, dic = _DICTIONARY.with_suffix(".aff"), _DICTIONARY.with_suffix(".dic")
        # the library accepts missing files and then knows no word at all
        if not (aff.is_file() and dic.is_file()):
            raise OSError(f"no dictionary at {_DICTIONARY}")
        h = _library()
        words = ctypes.POINTER(ctypes.c_char_p)
        h.Hunspell_create.restype = ctypes.c_void_p
        h.Hunspell_create.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        h.Hunspell_spell.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        h.Hunspell_suggest.argtypes = [ctypes.c_void_p, ctypes.POINTER(words), ctypes.c_char_p]
        h.Hunspell_free_list.argtypes = [ctypes.c_void_p, ctypes.POINTER(words), ctypes.c_int]
        self.h = h
        self.handle = h.Hunspell_create(_path(aff), _path(dic))
        # a word every Arabic dictionary has: the files were really read
        if not self.spell("في"):
            raise OSError(f"the dictionary at {_DICTIONARY} could not be read")

    def spell(self, word: str) -> bool:
        return self.h.Hunspell_spell(self.handle, word.encode("utf-8")) != 0

    def suggest(self, word: str) -> list[str]:
        found = ctypes.POINTER(ctypes.c_char_p)()
        count = self.h.Hunspell_suggest(self.handle, ctypes.byref(found), word.encode("utf-8"))
        result = [found[i].decode("utf-8", "replace") for i in range(count)]
        self.h.Hunspell_free_list(self.handle, ctypes.byref(found), count)
        return result


def _get_checker() -> _Hunspell:
    """Loaded when first needed (a fraction of a second). Call with the lock held."""
    global _checker
    if _checker is None:
        _checker = _Hunspell()
    return _checker


def is_available() -> bool:
    try:
        with _lock:
            _get_checker()
        return True
    except (OSError, AttributeError):
        return False


@dataclass
class SpellIssue:
    word: str
    start: int
    end: int


def check_text(text: str, ignored: set[str] | None = None) -> list[SpellIssue]:
    """The misspelled Arabic words of a text, with where they are."""
    if not text or not is_available():
        return []
    ignored = ignored or set()
    issues: list[SpellIssue] = []
    seen_valid: set[str] = set()
    for match in _ARABIC_WORD_RE.finditer(text):
        raw = match.group()
        start, end = _trim_to_word_chars(raw)
        if start == end:
            continue
        word = raw[start:end]
        if word in ignored or word in seen_valid:
            continue
        with _lock:
            correct = _get_checker().spell(word)
        if correct:
            seen_valid.add(word)
            continue
        issues.append(SpellIssue(word=word, start=match.start() + start, end=match.start() + end))
    return issues


def get_suggestions(word: str, max_suggestions: int = 5) -> list[str]:
    if not is_available():
        return []
    with _lock:
        found = _get_checker().suggest(word)
    # not the word itself, nor a "correction" that cuts off a single letter
    kept = [s for s in found if s != word and all(len(part) > 1 for part in s.split())]
    return list(dict.fromkeys(kept))[:max_suggestions]


def is_word_correct(word: str) -> bool:
    """For the underlines: one word as typed. What is not Arabic is not judged."""
    match = _ARABIC_WORD_RE.search(word)
    if not match:
        return True
    start, end = _trim_to_word_chars(match.group())
    if start == end or not is_available():
        return True
    with _lock:
        return _get_checker().spell(match.group()[start:end])
