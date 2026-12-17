# YouTube Guitar Tab Parser

Turns a scrolling YouTube guitar tab video into a single PDF.

## Install

Download the zip for your OS from the [latest release](https://github.com/happylife10201020/youtube-guitar-tab-parser/releases/latest) and unzip it.

Windows: unzipping gives a `GuitarTabParser` folder. Run `GuitarTabParser.exe` inside it, and keep the folder together -- the exe needs the files beside it. Windows may warn that the app is unsigned. Click "More info", then "Run anyway".

macOS: run `GuitarTabParser.app`. If macOS blocks it, control-click the app and choose Open.

## Use

1. Paste a YouTube URL and click Generate Tab PDF.
2. A frame from the video appears. Drag a box around the tab area and click Confirm.
3. The PDF opens when done. It is saved in a `tabs` folder next to the app, named after the video. If that folder is not writable (for example, macOS ran the app from a read-only copy), it goes to `~/Documents/GuitarTabParser/tabs` instead. You can pick any folder with Browse.

### Options

Click Options to open these settings.

- Song title: printed at the top of every page. Leave it empty for no title. Pages are numbered (for example 2/5) whenever there is more than one.
- Line spacing: blank space between tab lines, 0-20 mm. Useful when you want room to write fingerings. Off by default.
- Fit more bars on a line (on by default): shrinks the empty space between notes, so busy bars keep their spacing and sparse bars get shorter, then joins the captures end to end and breaks rows at bar lines. The captured images are only cut and joined, never redrawn, so nothing can be misread. Untick it to get one capture per line at full width, as before.
- Tab size (2-5 mm, default 3): the gap between tab strings when packing is on. Tab drawn larger than this, which some videos do, is scaled down to it; smaller tab is never enlarged.

A small page preview next to the settings updates as you type or drag, and shows how many lines fit on the first page. Before a video is cropped it draws sample lines; after a crop it uses that video's real line height, scaled for the tab size. A title too long for the page is shrunk to fit.

### Updates

The app checks GitHub for a newer release on startup and downloads it in the background. To check again without restarting, click "Check for updates" at the bottom of the window. When a new version is ready, that button turns into "Restart to update"; nothing is replaced until you click it. If the check or download fails, the app just carries on.

Updating needs write access to where the app is installed. A macOS app still running from a read-only Gatekeeper copy will not update itself -- move it to Applications first.

Windows builds up to 1.5.2 cannot update themselves. If you have one, download 1.6.0 or later from the releases page once; from then on it updates itself.

macOS builds before 1.5.2 could not reach GitHub at all (the packaged app could not find the system's certificates), so they never saw an update. If you have one, download 1.5.2 or later from the releases page once; from then on it updates itself.

| 1. Start | 2. Downloading |
|---|---|
| ![Start](assets/screenshots/01-ready.png) | ![Downloading](assets/screenshots/02-downloading.png) |

| 3. Pick the tab area | 4. Done |
|---|---|
| ![Pick the tab area](assets/screenshots/03-select-region.png) | ![Done](assets/screenshots/04-done.png) |

## What it does

- Downloads the video (video track only, so no ffmpeg needed)
- Crops every frame to the area you picked
- Drops duplicate lines and blank frames
- Trims measures that repeat between lines
- Cuts the captures at bar lines and joins them end to end, so more bars fit on each line and the PDF has fewer pages (optional)
- Lays everything out on A4 pages (300 DPI, so they print at true size), with the song title on every page, page numbers, and optional line spacing
- Keeps itself and its YouTube downloader up to date

## Development

### Versioning

`version.py` holds the version (SemVer, `MAJOR.MINOR.PATCH`). Use a PATCH bump for fixes and a MINOR bump for new features. To release, bump it and push a matching tag like `v1.5.2`. CI refuses to build a release if the tag and the file disagree.

### CI

- Push to `main`: dev builds (`GuitarTabParserDev`, with a Details log box) are uploaded as workflow artifacts.
- Push a `v*` tag: release builds (`GuitarTabParser`, no log box; logs go to `last-run.log` in the app data folder) are built for macOS and Windows and attached to the GitHub release.

Both wait on the English-only check below, so a build never ships if it fails.

### English only

Everything a user can see is English: GUI text, the README, and commit subjects, which the release workflow turns into release notes. `tools/check_english.py` enforces that. It fails on Korean in any tracked source or doc file, and on a Korean commit message.

Run it yourself:

```sh
python tools/check_english.py                       # scan tracked files
python tools/check_english.py --commit-msg FILE     # scan a commit message
```

To catch mistakes before they leave your machine, turn on the hooks once per clone:

```sh
git config core.hooksPath .githooks
```

If a line truly needs Korean, put `allow-hangul` on it.

### Layout code

`clean_tab.py` cleans the captured frames and builds the PDF (`make_pdf`; it handles the A4 pages, titles and page numbers). `reflow.py` does the bar packing behind "Fit more bars on a line": it finds the staff lines and bar lines in each capture, trims faded previews of the next bar at the edges, joins captures with their staffs aligned, and scales tab down to the target size. Packing only crops, joins and rescales the captured pixels.

### Network access

All HTTPS calls (the update check and the yt-dlp update) go through `net.py`, which verifies certificates against the `certifi` bundle. A packaged macOS app cannot rely on the system's certificate paths, so without this every update check failed silently.

### Diagnostics

The app has a few command-line checks, useful for testing a packaged build. Each prints a result and exits without opening the window:

```sh
GuitarTabParser --selftest                 # OpenCV, Pillow and the bundled yt-dlp load (add a video file to test decoding)
GuitarTabParser --updatetest               # reach GitHub and report the latest release
GuitarTabParser --downloadtest "<url>"     # download a video end to end
```

### yt-dlp updates

YouTube changes often, and yt-dlp releases fixes just as often. A copy frozen into the app would go stale, so the app does not freeze it. The build ships yt-dlp as a wheel file. On first run the wheel is unpacked into the app data folder and loaded from there. On every start, a background check asks PyPI for a newer version and downloads it; the next start uses it.

App data folder: `~/Library/Application Support/GuitarTabParser` on macOS, `%LOCALAPPDATA%\GuitarTabParser` on Windows.

### App icon

The icon is drawn by `tools/make_icon.py`, which writes `assets/icon/` (`app.icns` for macOS, `app.ico` for Windows, `window.png` for the window). Edit the script and run it from the repo root to change the icon; the `.icns` step needs macOS.

### Build by hand

Windows (Python 3.10+):

```bat
build_windows.bat                    :: dev build   -> dist\GuitarTabParserDev\
set RELEASE=1 && build_windows.bat   :: release     -> dist\GuitarTabParser\
```

macOS (must run on a Mac; PyInstaller cannot cross-build):

```sh
chmod +x build_mac.sh
./build_mac.sh               # dev build -> dist/GuitarTabParserDev.app
RELEASE=1 ./build_mac.sh     # release   -> dist/GuitarTabParser.app
```

### Run from source

```sh
git clone https://github.com/happylife10201020/youtube-guitar-tab-parser.git
cd youtube-guitar-tab-parser
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Windows cmd:        .venv\Scripts\activate.bat
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt
```

GUI:

```sh
python app.py
```

CLI:

```sh
python main.py "<youtube_url>" <output_dir>
```

`--overlap <0-1>` sets how much of each line to trim as overlap. Leave it out to auto-detect; pass 0 to turn trimming off.

`--title "<song name>"` prints a title on every page, `--line-spacing <mm>` adds blank space between lines, `--tab-size <mm>` sets the string gap used for packing (default 3), and `--no-pack` prints one capture per line -- the same settings the GUI puts under Options.

## License

MIT. See [LICENSE](LICENSE).
