"""Starts the app in the Windows package. There is no console there: what would be
printed goes to log.txt beside the settings, and a failure to start is shown."""

import ctypes
import os
import sys
import traceback
from pathlib import Path


def message(text: str) -> None:
    if not os.environ.get("RAVEN_HEADLESS"):
        ctypes.windll.user32.MessageBoxW(None, text, "محاضر الاجتماعات", 0x10)


def run() -> None:
    import platformdirs

    folder = Path(platformdirs.user_config_dir("meeting-minutes"))
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / "log.txt"
    if sys.stderr is None or sys.stdout is None:
        sys.stdout = sys.stderr = open(log, "w", encoding="utf-8", buffering=1)
    try:
        from main import main

        main()
    except SystemExit as stop:
        if isinstance(stop.code, str):
            print(stop.code, file=sys.stderr)
            message(f"{stop.code}\n\n{log}")
        raise
    except Exception:
        traceback.print_exc()
        message(f"توقّف التطبيق بسبب خطأ. التفاصيل في:\n{log}")
        sys.exit(1)


run()
