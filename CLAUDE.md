# CLAUDE.md

Native Arabic meeting-minutes app (`nashamri/meeting-minutes`, public). Python UI drawn by **Raven** (a C11 GUI
library, patched for Arabic/RTL) through a ctypes binding; PDFs are made by **Typst**. `main` is the Raven rewrite
(v2.x). The old NiceGUI web version lives on the branch `legacy-web` and tag `v1.7.0`: do not port things from it
unless asked.

The user is Arabic-speaking: RTL and Arabic conventions matter in every UI change. They like suggestions before big
changes, then answer "yes / do option X". Commit only when asked, and hold commits when they say "don't commit until
I test". They don't worry about font licences.

## Environment quirks

- No `python3` on PATH. Use `nix-shell --run ".venv/bin/python -X utf8 ..."`, or perl/Edit for file edits.
- NixOS has a system `typst` on PATH, which can hide a missing bundled one: package checks verify paths are inside the package.
- Raven dev copy with patches applied: `~/tmp/raven_try/raven-rtl` (the app builds its own through `raven.nix`).
- Run the app: `./run.sh`. Tests: `tests/run.sh` (headless, throwaway HOME, then `test_jitter.py` at scales 1 to 1.75).
- Headless env: `RAVEN_HEADLESS=1 RAVEN_BACKEND=null RAVEN_WINDOW_SYSTEM= RAVEN_SCRIPT=...`. A headless
  `Rwindow_set_size` does NOT fire the resize callback: tests call `app._watch_size()` / `app._on_resize` directly.
- Real-window behaviour cannot be verified here; say so when a change only has headless tests.

## Code map

- `main.py`: entry, config (`CONFIG_DIR`, `config.json`; atomic save, unreadable file kept as `config.json.broken-<mtime>`).
  Keys: theme, look, ui_font, font, title_font, personal_dict, article_templates, meeting_templates, recent_meetings,
  known_targets, letter_recipients, letter_colleges, letter_coauthors, signer_name, signature_image, welcome_seen, meetings_root, update_last_seen_version.
- `app.py` (~2000 lines): class `App`, the main UI, autosave, preview/resize, new-meeting dialog, templates.
- `tabs.py` (`TABS`, `FRONT, ARTICLES, END, PDF`), `table_editor.py`, `spell_dialog.py`, `search_dialog.py`,
  `settings_dialog.py`: dialogs and tabs extracted from `app.py`; `App` has thin delegates.
- `letters_tab.py` (the الخطابات tab, last: Ctrl+5) and `letters_io.py` (read/write the `letters/` folder of a meeting, no UI): a letter is a
  small .typ that imports one topic and calls `hr-letter`/`college-letter`/`uni-letter` of `lib/letters.typ`. The decision number
  (N / meeting number / academic year) is baked into the file; N is the topic's place in the minutes (withdrawn not counted) and is
  refreshed when the PDFs are made. `Article.file` is the topic's file as read/written: a save that renames it retargets the letters.
  Files made by the app are named `<N>_تبليغ_<recipient>_<title>.typ` (memo: `<N>_مذكرة_<title>.typ`) and are renamed to follow
  recipient/title/number when the PDFs are made; any other name (older letters) is never renamed. The secretary's name
  (`signer_name`) goes to `lib/constants.typ` and her/his picture (`signature_image`) is copied to `lib/my-signature.<ext>` on every save.
  The `letters/` folder is never cleaned; files that are not letters are ignored.
- `welcome_dialog.py`: the four-page welcome dialog (a Carousel with its own buttons), opened once at the first start
  (`welcome_seen` in the config) and from the menu. Tests and smoke checks set `MEETING_MINUTES_NO_WELCOME=1`.
- `models.py` (`Meeting`, `Article`, `Member`), `typst_io.py` (read/write a meeting folder), `typst_tables.py`,
  `typst_runner.py`, `spell_check.py` (Hunspell), `underline.py`, `logic.py`, `rvui.py` (UI helpers), `recovery.py`.
- A meeting is a folder of Typst files (`main.typ`, one file per topic, `lib/`), readable and hand-editable. Keep
  reading hand-written and older meetings.
- `patches/`: Raven patches (arabic, datepick, dragtip, harfbuzz, menu, pdflinks, scrollbars, wrap, zspell), applied in
  alphabetical order, listed in `raven.nix`; Raven version pinned in `packaging/raven.json`.

## Rules that came from real bugs

- **Atomic writes** (temp file + `os.replace`) for config, recovery and every meeting file. `write_meeting` writes new
  files first, then `main.typ`, then removes only stale files matching `_OWN_ARTICLE_FILE`. `lib/*.typ` are rewritten on every save.
- **Autosave/recovery**: copy goes to `CONFIG_DIR/recovery.json`, never the meeting folder; every 20 s while dirty;
  `recovery_pending` blocks overwriting a copy awaiting an answer; `mark_clean` clears it. Opening a meeting over unsaved
  changes must ask (`open_after_asking`).
- **Dialogs are popups**: use `ui.scroll(..., fill=1)` with a fixed `height=min(wanted, window_height - 60)` so they fit
  short windows. Test with a short window.
- **Defaults stay neutral**: new topic has no related party, new meeting has no approval text.
- Don't reintroduce a spell-helper name that collides with a local (`spell = spell()` bug): the helper is `checker()`, imported as `_spell`.
- Build scripts use `cp *.py`, so new modules are packaged automatically. Keep it that way.
- Add a check to `tests/test_app.py` for every behaviour change.

## Packaging and CI

- Linux AppImage (`packaging/linux/build.sh`, zig cc + uv Python) and Windows zip cross-built on Linux
  (`packaging/windows/build.sh`); the macOS arm64 app (`packaging/macos/build.sh`, `launcher.c` embeds the bundle's Python so the Dock
  shows the app) is built natively on a `macos-latest` CI job and signed ad hoc (no Apple developer account), zipped with `ditto`. Intel Macs are not supported (user decision). Untested on real hardware until a tester reports. PDFium via `scripts/fetch-pdfium.sh`, Typst via `scripts/fetch-typst.sh`.
  Windows arm64 is deferred. A tester with a Mac checks the macOS builds.
- Package checks: `tests/smoke_package_macos.sh <zip>`, `tests/smoke_package.sh <AppImage>` (runs `tests/smoke_package.py` via `MEETING_MINUTES_ENTRY`) and
  `tests/check_windows_zip.sh <zip>`.
- CI (`.github/workflows/release.yml`) runs ONLY on pushed `v*` tags: test (lavapipe) -> linux + windows builds with
  smoke checks -> GitHub release. A hyphenated tag (`-rc1`) is a pre-release; the app's update check uses the latest
  full release. The tag must equal the `pyproject.toml` version minus any `-suffix`. nixpkgs is pinned to the
  `flake.lock` rev through `NIX_PATH`.
- **Release**: bump `version` in `pyproject.toml` (line 3) and `uv.lock` (line 24); commit; push `main`;
  `git tag vX.Y.Z`; `git push origin vX.Y.Z`; `gh run watch <id>`. Ask before tagging or deleting tags/releases.
- Current state: v2.3.1 released; v2.3.0 had the first macOS arm64 build (rc7 passed the package smoke test; real-window behaviour on a Mac depends on a tester). The macOS CI job sometimes gets no runner ("capacity"): rerun it with `gh run rerun <id> --failed`; `macos-14` is rejected for this repo. Before that: v2.1.1 tagged (the letters tab and the settings for the secretary's name and signature came with 2.1.0). The
  `v2.0.2-rc1` pre-release and tag were deleted. The Node 24 action bumps have run fine in CI since v2.0.2.

## Open ideas (offered, not started)

LICENSE file (none yet), release description, carry forward unfinished topics, decisions list across meetings, export
options, per-cell bold in the table editor, last-saved indicator, `letters.typ` hard-codes "المجلس العلمي", further
`app.py` splitting (preview/resize, templates), Windows arm64, Apple signing/notarization (needs a paid account).
