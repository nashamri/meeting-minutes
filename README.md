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
| macOS 12 or later, Apple Silicon (M1 and newer) | `meeting-minutes-macos-arm64.zip`: unzip it, move "Meeting Minutes.app" to Applications (Intel Macs are not supported) |

- The Windows program is not signed: if Windows warns, choose "More info", then "Run anyway".
- On Linux the app needs a Vulkan driver (the `vulkan-loader` or `libvulkan1` package and the driver of the graphics
  card, which most distributions have already). It runs on any distribution from 2018 on.

### Running the app on a Mac

The Mac app is not signed by an Apple developer (that needs a paid account), so macOS blocks it the first time. Once:

1. Download `meeting-minutes-macos-arm64.zip` from the Releases page and unzip it (double-click it in Finder).
2. Drag **Meeting Minutes.app** to the **Applications** folder.
3. Open the Terminal (Applications, Utilities) and run this once to remove the block that macOS puts on downloaded files:

   ```sh
   xattr -cr "/Applications/Meeting Minutes.app"
   ```

4. Open the app from Applications or Launchpad. From then on it opens like any other app.

If you prefer not to use the Terminal: open the app once (macOS refuses), then go to **System Settings, Privacy & Security**, scroll down to the message about "Meeting Minutes" and choose **Open Anyway**. On older versions of macOS, right-click the app, choose **Open**, then **Open** again.

The app needs a Mac with Apple Silicon (M1 or newer) and macOS 12 or later. If it closes right away, run `/Applications/Meeting\ Minutes.app/Contents/MacOS/meeting-minutes` in the Terminal and send the messages it prints with a bug report.

The app looks for updates at start and shows a button when a newer release exists.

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
tests/smoke_package.sh dist/meeting-minutes-x86_64.AppImage   # starts a built AppImage offscreen and uses what it ships
tests/check_windows_zip.sh dist/meeting-minutes-windows.zip       # checks that the Windows package has all its files
```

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
| `raven-menu.patch` | in menus of the platform looks (native look) right to left, the text keeps a margin from the edge it starts at, and icons, checks and shortcuts are on the mirrored sides |
| `raven-pdflinks.patch` | a click on a link of the PDF viewer opens the address or goes to the page |
| `raven-scrollbars.patch` | the bars of a scroll box can be pressed where they cover a field or a button |

## Packages

```sh
packaging/linux/build.sh     # dist/meeting-minutes-x86_64.AppImage
packaging/windows/build.sh   # dist/meeting-minutes-windows.zip (cross-built on Linux)
packaging/macos/build.sh     # dist/meeting-minutes-macos-arm64.zip (on a Mac with Apple Silicon)
```

Both need Nix, build Raven and HarfBuzz with `zig cc`, and bundle a standalone Python, Typst, Hunspell and PDFium.
The AppImage is built against glibc 2.28; the Vulkan, Wayland and keyboard libraries and the graphics drivers are the
system's.
The Mac app is built on a Mac (Cocoa and Metal need Apple's SDK): CI uses a `macos-latest` runner. It is signed ad hoc only.
