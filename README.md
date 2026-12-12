# محاضر الاجتماعات — Raven version

The meeting minutes app with a native interface drawn by
[Raven](https://github.com/oscar-soirey/Raven) instead of a web view.
Same settings file, same meeting folders, same Typst output as the original.

```sh
./run.sh        # needs Nix; the first run builds Raven and installs the packages
tests/run.sh    # drives the app offscreen, with a throwaway home folder
packaging/windows/build.sh   # dist/meeting-minutes-windows.zip, built on Linux
packaging/linux/build.sh     # dist/meeting-minutes-x86_64.AppImage, built on Linux
```

## Files

| | |
|---|---|
| `app.py` | the interface |
| `rvui.py` | a small layer over Raven's Python binding |
| `logic.py` | what the interface does not draw: Arabic dates and numbers, meeting folders, search, update check |
| `main.py` | settings and templates (the config file), and the start of the app |
| `models.py`, `typst_*.py` | the meeting, and reading and writing it as Typst |
| `spell_check.py` | spell check with the native Hunspell library and the same Arabic dictionary |
| `underline.py` | underlines misspelled words while typing, with that checker |
| `recovery.py` | the copy of unsaved changes, kept apart to bring them back after a crash |
| `table_editor.py` | the dialog that edits a table: grid, handles, language, source |
| `spell_dialog.py`, `search_dialog.py`, `settings_dialog.py` | the dialogs of the spell check, the search of all meetings, and the settings |
| `tabs.py` | the tabs of the window and their numbers |
| `shell.nix` | Linux: Raven with our patches, Python, typst |
| `flake.nix`, `package.nix`, `raven.nix` | `nix build` / `nix run` for the app, `nix develop` for the shell (nixpkgs pinned by `flake.lock`) |
| `packaging/` | the Raven version (`raven.json`), the Windows build and the Linux AppImage build |
| `patches/raven-arabic.patch` | the Arabic fixes to Raven |
| `patches/raven-harfbuzz.patch` | HarfBuzz shaping, on top of the first |
| `patches/raven-wrap.patch` | right-to-left lines wrap at their width as drawn |
| `patches/raven-zspell.patch` | a spell checker of the application; underlines under Arabic |
| `patches/raven-datepick.patch` | choosing the day the date picker already shows still tells the application |
| `patches/raven-dragtip.patch` | the label of a drag is beside the pointer on the side the text reads from, and inside the window |
| `patches/raven-pdflinks.patch` | a click on a link of the PDF viewer opens the address or goes to the page |
| `patches/raven-scrollbars.patch` | the bars of a scroll box can be pressed where they cover a field or a button |

## The Raven patches

- Right-to-left layout: text fields and the editor are right-aligned.
- Cursor, clicks, selection and arrow keys follow Arabic and mixed text.
- A line without letters yet (`- `) is right to left.
- Typing no longer shifts the letters already typed.
- Wrapped and aligned labels measure Arabic as it is drawn.
- Ctrl shortcuts work while the Arabic keyboard layout is active.
- Right-to-left text is shaped by HarfBuzz: ligatures, vowel marks placed as
  the font says, and every Arabic-script letter joined.
- Long right-to-left lines wrap by their width as drawn, up to the edge.

## Different from the web version

- The PDF preview shows PNG pages (Raven cannot draw Typst's SVG).
- Date and time have their own field and picker, instead of one popup.
- Closing the window with unsaved changes asks first.
- Spelling is checked by Hunspell alone, not CAMeL Tools: about 35 MB instead of
  more than 1 GB, and suggestions at once.
- Packages: an AppImage (x86_64) and a Windows zip; no macOS or arm64 build yet.


## Releasing

Nothing runs on an ordinary push. Change `version` in `pyproject.toml`, commit, then push a tag:

```
git tag v1.8.0 && git push origin v1.8.0
```

`.github/workflows/release.yml` then runs the tests (on the software Vulkan driver) and builds the AppImage and the
Windows zip, and, if all three succeed, makes the GitHub release with both files. The tag has to match the version
in `pyproject.toml`. A tag with a hyphen, such as `v1.8.0-rc1`, makes a pre-release, which the update check of the
app does not see: use one to try the workflow.
