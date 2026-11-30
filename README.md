# RAW Image Converter

A lightweight Windows utility that imports RAW photos and converts them to
JPG, PNG, WEBP, AVIF, TIFF and BMP. It develops RAW files with LibRaw, shows a
real developed preview, offers optional colour correction, and converts whole
folders in the background.

Workflow: **import folder → preview and edit → choose output format → choose
destination → convert all**.

## Getting the application

Download `RAWImageConverter_Setup.exe` and run it. It installs like any Windows
program, adds a Start Menu entry, offers a desktop shortcut and uninstalls from
Settings. No Python, no FFmpeg and no other downloads are needed: LibRaw, Qt
and every image codec are inside the installer.

Windows 10 and 11, 64 bit.

## What it does

**Input formats**

- RAW: ARW, SR2, SRF (Sony), CR2, CR3, CRW (Canon), NEF, NRW (Nikon), RAF
  (Fujifilm), RW2 (Panasonic), ORF (Olympus), DNG (Adobe), PEF (Pentax), plus
  RWL, ERF, MRW, IIQ, 3FR, MEF, MOS, DCR, KDC, X3F, SRW and GPR.
- Standard: JPG, PNG, WEBP, AVIF, TIFF, BMP, GIF (first frame), PPM, ICO.

**Output formats**

| Format | Options |
| --- | --- |
| JPEG | Quality 1-100 (default 95), chroma subsampling, progressive |
| PNG | Compression 0-9, 8 or 16 bit, transparency |
| WEBP | Quality, lossless |
| AVIF | Quality, 8/10/12 bit, lossless |
| TIFF | None / LZW / Deflate / PackBits / JPEG, 8 or 16 bit |
| BMP | Uncompressed 8 bit |

**Importing**

Add Files, Add Folder, or drag and drop. Folders are scanned recursively in the
background, duplicates are skipped, and the queue shows a thumbnail, file name,
format, resolution, size, status, output format and progress for each image.
Sort by any column, search by file name, and filter to RAW, standard, converted,
not converted or failed images.

**Preview**

The preview panel develops RAW files properly through LibRaw rather than showing
the camera's embedded thumbnail. Zoom in and out, fit to window, view at actual
size, compare before and after, show the two side by side, and step through the
queue with Page Up and Page Down.

**RAW development**

Camera, automatic or custom white balance, exposure compensation, highlight
handling and recovery, shadow recovery, demosaicing quality (Linear through
DHT), colour space (sRGB, Adobe RGB, Wide Gamut, ProPhoto, XYZ, raw), 8 or 16
bit processing, embedded camera profile and noise reduction.

**Colour correction is optional**

The `Apply colour correction` checkbox is off by default. With it off, files
convert straight from the RAW development with nothing added. With it on you get
exposure, brightness, contrast, highlights, shadows, whites, blacks,
temperature, tint, saturation, vibrance, clarity, sharpness, gamma and hue, plus
auto colour, auto white balance, auto exposure and auto contrast, with undo,
redo and reset. Every edit is non-destructive: original files are opened read
only and never modified.

**Output**

Preserve EXIF, orientation and ICC profiles; GPS is dropped unless you ask for
it. Resize by percentage, by width and height, or by longest edge, with or
without the aspect ratio. Add a prefix or suffix. Send everything to one folder,
mirror the original folder structure, or create a subfolder per format. Existing
files are never overwritten: a number is appended instead.

**Batch conversion**

Convert All runs the queue across several worker threads, with per file and
overall progress, the current file name, speed, estimated time left, pause,
resume and cancel. A file that fails does not stop the rest, and a summary at
the end reports converted, failed, cancelled and skipped counts with the total
time. Conversion history is kept between sessions.

**Right click a file** for preview, open image, open containing folder, open the
converted file, open the output folder, convert, change output format, change
format and convert again, remove, image information, copy file name and copy
file path.

## Keyboard

| Shortcut | Action |
| --- | --- |
| Ctrl+O / Ctrl+Shift+O | Add files / add folder |
| Delete | Remove selected |
| Ctrl+A | Select all |
| F5 / Ctrl+F5 | Convert all / convert selected |
| F6 / F7 | Pause or resume / cancel |
| Ctrl+0 / Ctrl+1 | Fit to window / actual size |
| Ctrl++ / Ctrl+- | Zoom in / out |
| Page Up / Page Down | Previous / next image |
| Ctrl+Z / Ctrl+Y | Undo / redo adjustment |
| Ctrl+R | Reset adjustments |
| Ctrl+H | Conversion history |
| Ctrl+, | Settings |

## Command line

```bash
RAWImageConverter.exe path\to\folder
```

```bash
RAWImageConverter.exe --selftest
```

`--selftest` decodes a generated RAW file and writes every output format, which
is how the build verifies the packaged application. `--selftest-ui` builds the
window and closes it again. `--version` and `--help` do what they say.

## Building the installer yourself

On Windows with Python 3.10 or newer and [Inno Setup 6](https://jrsoftware.org/isdl.php):

```powershell
.\build_tools\build_windows.ps1
```

That creates a virtual environment, runs the tests, freezes the application with
PyInstaller, self tests the frozen build and writes
`installer\RAWImageConverter_Setup.exe`.

The same build runs in GitHub Actions
(`.github/workflows/build-windows-installer.yml`), which additionally installs
the result silently, runs the installed application, checks the Start Menu
shortcut, uninstalls it again and uploads the installer as a build artifact.

## Running from source

```bash
python -m pip install -r requirements-dev.txt
```

```bash
python main.py
```

```bash
python -m pytest -q
```

The tests generate their own RAW file, so no sample photos are needed. They run
headless with `QT_QPA_PLATFORM=offscreen`.

## Project layout

```
main.py                     launcher
rawconverter/
  main.py                   entry point and command line flags
  formats.py                input and output format tables
  queue_item.py             queue data item
  selftest.py               RAW fixture builder and the packaged self test
  logging_setup.py          rotating log file
  raw_processor/            LibRaw decoding and RAW settings
  color_correction/         adjustments, pipeline maths, automatic corrections
  image_converter/          loading, resizing, encoding, naming, conversion
  metadata/                 EXIF and ICC reading and writing
  preview/                  thumbnail and preview cache
  workers/                  folder scanning, loaders, batch runner
  ui/                       main window, dialogs, theme
  widgets/                  queue table, preview, edit, RAW and output panels
  resources/                application icon
tests/                      automated tests
build_tools/                PyInstaller spec, Inno Setup script, build script
```

Image processing is independent of the interface: everything under
`raw_processor`, `color_correction`, `image_converter`, `metadata` and `preview`
works without Qt and is covered by the tests.

## Logs

`%LOCALAPPDATA%\RAWImageConverter\logs\rawimageconverter.log`, reachable from
Help, Open Log Folder.

## Licence

MIT. LibRaw is used through rawpy under the LGPL 2.1, Qt through PySide6 under
the LGPL 3, and Pillow under the MIT-CMU licence.
