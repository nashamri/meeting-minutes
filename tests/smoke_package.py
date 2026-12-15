"""Starts the app of a built package and uses what it ships: every module, Hunspell, Typst and its fonts,
PDFium, and Raven. Run with the Python of the package, offscreen (see tests/smoke_package.sh); it prints what
failed and exits with 1, or prints "smoke test passed" and exits with 0.

Nothing here is a test of the features (tests/test_app.py does that, on the source): it is the check that the
package has all that the app needs, which the tests of the source cannot know."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

failures: list[str] = []


def step(name: str, function) -> None:
    try:
        function()
        print(f"ok    {name}")
    except Exception:
        print(f"FAIL  {name}")
        traceback.print_exc()
        failures.append(name)


def expect(condition, message: str) -> None:
    if not condition:
        raise AssertionError(message)


import app as appmodule  # noqa: E402  (a module missing from the package stops here)

here = Path(appmodule.__file__).resolve().parent
work = Path(tempfile.mkdtemp())


def import_every_module() -> None:
    names = sorted(p.stem for p in here.glob("*.py") if p.stem not in ("start",))
    expect(len(names) >= 15, f"only {names} in {here}")
    for name in names:
        importlib.import_module(name)


def inside_package(path, what: str) -> None:
    """What the package ships is used, not one of the system that would hide that it is missing."""
    resolved = Path(path).resolve() if path else None
    expect(resolved is not None and resolved.is_file(), f"{what} is not in the package")
    expect(here in resolved.parents or here.parent in resolved.parents, f"{what} is not the one of the package: {resolved}")


def spell() -> None:
    import spell_check

    inside_package(os.environ.get("HUNSPELL_LIBRARY"), "the Hunspell library")
    try:  # the reason, which is_available() hides
        with spell_check._lock:
            spell_check._get_checker()
    except Exception as error:
        raise AssertionError(f"Hunspell: {type(error).__name__}: {error} (library {os.environ.get('HUNSPELL_LIBRARY')}, dictionary {spell_check._DICTIONARY})") from error
    expect(spell_check.is_available(), "Hunspell or the Arabic dictionary is missing")
    expect(spell_check.check_text("مممممممم", set()), "a word that is not a word was not flagged")
    expect(not spell_check.check_text("السلام عليكم", set()), "a right word was flagged")


def make_meeting():
    import typst_io
    from models import Article, Meeting, Member

    meeting = Meeting(name="لجنة الفحص", number="الأولى", number_num="1", academic_year="1448هـ",
                      date="1 / 1 / 2026", time="العاشرة صباحاً", time_digital="10:00")
    meeting.members = [Member(name="عضو")]
    meeting.articles = [Article(title="موضوع", body="نص الموضوع.", decision="يوافق.")]
    folder = work / "meeting"
    typst_io.write_meeting(meeting, folder)
    return folder


def typst() -> None:
    from typst_runner import find_typst, typst_font_dir

    program = find_typst()
    inside_package(program, "typst")
    expect(typst_font_dir() is not None and here in Path(typst_font_dir()).resolve().parents, "the fonts for typst are not in the package")
    folder = make_meeting()
    result = subprocess.run([str(program), "compile", "--font-path", str(typst_font_dir()), "--ignore-system-fonts",
                             str(folder / "main.typ"), str(folder / "main.pdf")],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=120)
    expect(result.returncode == 0, result.stderr[:500])
    expect((folder / "main.pdf").stat().st_size > 5000, "the PDF is empty")


def the_app() -> None:
    import raven as r

    app = appmodule.App()
    app.start()
    for _ in range(10):
        r.Rdraw_frame()
    folder = work / "meeting"
    expect(app.open_meeting_at(folder), "the meeting written above does not open")
    expect(app.meeting.articles and app.meeting.articles[0].title == "موضوع", "the meeting was read wrongly")
    inside_package(os.environ.get("RAVEN_PDFIUM"), "the PDFium library")
    expect(r.Rpdf_is_available(), "PDFium is missing")
    app.pdf_path = folder / "main.pdf"
    app.build_preview()
    for _ in range(10):
        r.Rdraw_frame()
    expect(app.page_total >= 1, "the viewer shows no page of the PDF")
    for index in range(4):
        app.switch_tab(index)
        for _ in range(3):
            r.Rdraw_frame()


step("every module of the package imports", import_every_module)
step("Hunspell and the dictionary", spell)
step("typst and its fonts make a PDF", typst)
step("the app starts, opens a meeting and shows its PDF", the_app)

if failures:
    print(f"{len(failures)} failed: {', '.join(failures)}")
    sys.exit(1)
print("smoke test passed")
sys.exit(0)
