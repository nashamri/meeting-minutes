"""Typing at a fractional display scale must not move the letters already typed.
Run by tests/run.sh with RAVEN_SCALE set: types a line into the session number field
(a field of the right-to-left form) and compares the pictures after each key."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import raven as r

import app as appmodule

TEXT = "السلام عليكم ورحمة الله"
scale = float(os.environ.get("RAVEN_SCALE", "1"))

app = appmodule.App()
app.start()
r.Rset_animations_enabled(False)


def frames(count=4):
    for _ in range(count):
        r.Rdraw_frame()


def shot():
    pointer, width, height = r.Rwindow_capture(app.window)
    if not pointer:
        print("no picture: a GPU backend is needed")
        sys.exit(2)
    data = ctypes.string_at(pointer, width * height * 4)
    r.Rpixels_free(pointer)
    return data, width


frames()
field = r.Rwidget_find(app.window, "number")
r.Rwidget_focus(field)
frames()
x, y, w, h = r.Rwidget_get_rect(field)
left, right, top, bottom = int(x * scale), int((x + w) * scale), int(y * scale), int((y + h) * scale)
previous = None
last_left = None  # where the text began after the previous key
bad = []
for count, letter in enumerate(TEXT, 1):
    r.Rwindow_inject_text(app.window, letter)
    frames()
    picture, width = shot()
    if previous is not None:
        changed = [c for c in range(left, right)
                   if any(picture[(row * width + c) * 4:(row * width + c) * 4 + 4] != previous[(row * width + c) * 4:(row * width + c) * 4 + 4]
                          for row in range(top, bottom))]
        # the new letter and the ones before it (they change shape) may change; what is further right must not
        if count > 3 and changed and last_left is not None and changed[-1] > last_left + 36:
            bad.append((count, letter, changed[0], changed[-1], last_left))
        if changed:
            last_left = changed[0]
    previous = picture
for item in bad:
    print("FAIL  letter %d %r: columns %d..%d changed, text started at %d" % item)
print(("ok    " if not bad else "FAIL  ") + f"typing at scale {scale} moves no settled letter")
sys.exit(1 if bad else 0)
