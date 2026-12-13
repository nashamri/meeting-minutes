"""Resolve which `typst` binary to invoke at runtime.

Lookup order:
  1. A vendored copy under `vendor/typst/<platform>/` next to the source
     (so `scripts/fetch-typst.sh` lets devs exercise the bundled path).
  2. A `typst` on PATH (Nix flake wires this; manual installs hit it too).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def _platform_dir() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _exe_name() -> str:
    return "typst.exe" if sys.platform == "win32" else "typst"


def _candidates() -> list[Path]:
    exe = _exe_name()
    out: list[Path] = []
    here = Path(__file__).resolve().parent
    out.append(here / "vendor" / "typst" / _platform_dir() / exe)
    return out


def find_typst() -> Path | None:
    for c in _candidates():
        if c.is_file():
            return c
    sys_path = shutil.which("typst")
    return Path(sys_path) if sys_path else None


def typst_font_dir() -> Path | None:
    """Directory of bundled .ttf/.otf files to pass to `typst --font-path`.

    Returns None if the dir is missing or empty so we don't pass an empty
    --font-path that would shadow the system font set on the user's machine.
    """
    base = Path(__file__).resolve().parent
    candidate = base / "assets" / "typst_fonts"
    if not candidate.is_dir():
        return None
    for p in candidate.iterdir():
        if p.suffix.lower() in (".ttf", ".otf", ".ttc"):
            return candidate
    return None


def font_args() -> list[str]:
    """With bundled fonts, typst uses only those: the same PDF on every machine."""
    fonts = typst_font_dir()
    return ["--font-path", str(fonts), "--ignore-system-fonts"] if fonts else []


def compile_file(source: Path, output: Path | str, root: Path | None = None, ppi: int | None = None, timeout: float = 60) -> str:
    """Compiles a Typst file (to a PDF, or to pictures when `output` is a PNG pattern and `ppi` is given).
    Returns "" when it worked, else what typst said (or why it could not run)."""
    typst = find_typst()
    if typst is None:
        return "لم يتم العثور على برنامج typst. الرجاء تثبيته."
    command = [str(typst), "compile", *font_args()]
    if root is not None:
        command += ["--root", str(root)]
    command += [str(source), str(output)]
    if ppi is not None:
        command += ["--ppi", str(ppi)]
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, **extra)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if result.returncode == 0:
        return ""
    return (result.stderr or result.stdout).strip()[:400] or "خطأ غير معروف"
