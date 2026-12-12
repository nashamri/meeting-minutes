# محاضر الاجتماعات — Meeting Minutes

An app to write the minutes of a meeting in Arabic and export them as a PDF. The interface is native, drawn by
[Raven](https://github.com/oscar-soirey/Raven) (patched for Arabic: right-to-left layout and editing, HarfBuzz
shaping), and the PDF is made by [Typst](https://typst.app).

A meeting is a folder of Typst files (`main.typ`, one file per topic, a `lib/` folder), so the minutes can always be
opened and edited by hand, and the app reads meetings written by hand or by earlier versions of it.

## Install

Download the latest release from the [Releases](https://github.com/nashamri/meeting-minutes/releases) page.

| Platform | File |
| --- | --- |
| Windows 10 / 11 (64-bit) | `meeting-minutes-windows.zip`: unzip the whole folder and run `meeting-minutes.exe` |
| Linux (x86_64) | `meeting-minutes-x86_64.AppImage`: `chmod +x` it and run it |

- The Windows program is not signed: if Windows warns, choose "More info", then "Run anyway".
- On Linux the app needs a Vulkan driver (the `vulkan-loader` or `libvulkan1` package and the driver of the graphics
  card, which most distributions have already). It runs on any distribution from 2018 on.
- There is no macOS or arm64 build yet.

The app looks for updates at start and shows a button when a newer release exists.

## What it does

- **Meeting data:** the council or committee, academic year, session number (and its Arabic wording), date with a
  picker, time, and the members with their attendance. The fields that are needed are marked when a save is refused.
- **Topics:** a title, a description with bold, italic, lists and links, a decision, what it rests on, and the party
  it concerns. Topics are reordered by dragging or with Ctrl+↑/↓, filtered with `/`, and can be *withdrawn* (نُسحب):
  kept in the folder with its `#include` commented out, as one does by hand.
- **Tables:** a grid editor with handles to size columns and rows, a language for the table (`ar` or `en`, written as
  `#context { set text(lang: ...) }` around it), cells shown as the text they make, and the Typst source.
- **Undo and redo** (Ctrl+Z, Ctrl+Shift+Z) for members, topics and tables, with no confirmation dialogs.
- **Spell check** in Arabic, with Hunspell: misspelled words are underlined while typing, with suggestions on a
  right click and a personal dictionary.
- **Templates:** a meeting template (council, members, approval text) and templates for topics, saved from the
  app and offered when a new meeting or topic starts.
- **Search** across all meetings (Ctrl+F), grouped by meeting, with the matches in bold.
- **PDF preview** in the app, with zoom, selection and working links; printing, and printing only the signatures page.
- **Saving safely:** every file is written whole or not at all, and a copy of unsaved changes is kept every 20
  seconds and offered back after a crash.
- **Look:** light or dark, three looks for the controls (flat, glass, native), and four fonts for the interface.

Ctrl+Shift+P opens a list of all commands with their shortcuts.

## Settings and files

- Meetings are saved under `<meetings folder>/<council>/<year>/<number>/المحضر`. The meetings folder is set in the
  settings (by default a folder in Documents).
- The settings file (also the templates and the recent meetings) is `config.json` in the user's config folder; its
  place is shown in the settings dialog, which can also edit it. A file that cannot be read is kept as
  `config.json.broken-<time>` beside it before it is replaced.
- If something fails on Windows, the details are in `log.txt` beside the settings file.

## Running from the source

Linux, with [Nix](https://nixos.org/download):

```sh
./run.sh        # the first run builds Raven (with our patches) and installs the Python packages
nix run         # or: nix build, nix develop
```

Other systems need Python 3.12, `uv`, Raven built with the patches of `patches/` (see `raven.nix`), Typst, and the
Hunspell and PDFium libraries; the Nix files show the details.

```sh
tests/run.sh    # drives the app offscreen with a throwaway home folder, and checks that typing moves no letter
```

## Files

| | |
|---|---|
| `app.py` | the interface |
| `rvui.py` | a small layer over Raven's Python binding |
| `logic.py` | what the interface does not draw: Arabic dates and numbers, meeting folders, search, update check |
| `main.py` | settings and templates (the config file), and the start of the app |
| `models.py`, `typst_*.py` | the meeting, and reading and writing it as Typst |
| `spell_check.py` | spell check with the native Hunspell library and an Arabic dictionary |
| `underline.py` | underlines misspelled words while typing, with that checker |
| `recovery.py` | the copy of unsaved changes, kept apart to bring them back after a crash |
| `table_editor.py` | the dialog that edits a table: grid, handles, language, source |
| `spell_dialog.py`, `search_dialog.py`, `settings_dialog.py` | the dialogs of the spell check, the search of all meetings, and the settings |
| `tabs.py` | the tabs of the window and their numbers |
| `shell.nix` | Linux: Raven with our patches, Python, typst |
| `flake.nix`, `package.nix`, `raven.nix` | `nix build` / `nix run` for the app, `nix develop` for the shell (nixpkgs pinned by `flake.lock`) |
| `packaging/` | the Raven version (`raven.json`), the Windows build and the Linux AppImage build |
| `scripts/` | download the pinned Typst and PDFium |
| `tests/` | the test suite, run offscreen |

## The Raven patches

Raven is used as it is, plus the patches of `patches/`, applied in alphabetical order by the packaging scripts and
listed in `raven.nix`. The Raven version is pinned in `packaging/raven.json`.

| Patch | What it does |
|---|---|
| `raven-arabic.patch` | right-to-left layout in text fields and the editor; cursor, clicks, selection and arrow keys follow Arabic and mixed text; a line without letters yet (`- `) is right to left; typing no longer shifts the letters already typed; Ctrl shortcuts work while an Arabic keyboard layout is active |
| `raven-harfbuzz.patch` | right-to-left text shaped by HarfBuzz: ligatures, vowel marks placed as the font says, every Arabic-script letter joined |
| `raven-wrap.patch` | long right-to-left lines wrap by their width as drawn, up to the edge |
| `raven-zspell.patch` | a spell checker supplied by the application; underlines under Arabic |
| `raven-datepick.patch` | choosing the day the date picker already shows still tells the application |
| `raven-dragtip.patch` | the label of a drag is beside the pointer on the side the text reads from, and inside the window |
| `raven-pdflinks.patch` | a click on a link of the PDF viewer opens the address or goes to the page |
| `raven-scrollbars.patch` | the bars of a scroll box can be pressed where they cover a field or a button |

## Packages

```sh
packaging/linux/build.sh     # dist/meeting-minutes-x86_64.AppImage
packaging/windows/build.sh   # dist/meeting-minutes-windows.zip (cross-built on Linux)
```

Both need Nix, build Raven and HarfBuzz with `zig cc`, and bundle a standalone Python, Typst, Hunspell and PDFium.
The AppImage is built against glibc 2.28; the Vulkan, Wayland and keyboard libraries and the graphics drivers are the
system's.

## Releasing

Nothing runs on an ordinary push. Change `version` in `pyproject.toml` (and `uv.lock`), commit, then push a tag:

```sh
git tag v1.8.0 && git push origin v1.8.0
```

`.github/workflows/release.yml` then runs the tests (on the software Vulkan driver) and builds the AppImage and the
Windows zip, and, if all three succeed, makes the GitHub release with both files. The tag has to match the version
in `pyproject.toml`. A tag with a hyphen, such as `v1.8.0-rc1`, makes a pre-release, which the update check of the
app does not see: use one to try the workflow.
