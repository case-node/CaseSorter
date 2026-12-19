[casesorter-readme.md](https://github.com/user-attachments/files/36599241/casesorter-readme.md)
# CASE SORTER

A zero-dependency Windows Downloads organizer built with Python's standard library and Tkinter. Sweeps cluttered folders into clean categories with a dark-cyan cyberpunk UI.

## Features

* **Automatic Categorization:** Sorts loose files into `Installers`, `Archives`, `Images`, `Videos`, `Audio`, `Documents`, `Code`, and `Other`.
* **Dry Run / Preview:** Review every planned file move before touching your filesystem.
* **Safe Duplicate Handling:** Never overwrites existing files—automatically appends `_1`, `_2`, etc., if a filename collision occurs.
* **Stale File Flagging:** Highlights files that have gone untouched for 30+ days directly in the log.
* **Custom Target Folder:** Defaults to `Downloads`, with a folder picker to organize any directory.

## Requirements

* Windows 10 / 11
* Python 3.12+ (Standard Library only)

## Run from Source

```powershell
py sorter_gui.pyw
```

## Build Standalone Executable

Requires `pyinstaller` (`py -m pip install pyinstaller`):

```powershell
py -m PyInstaller --onefile --windowed --icon="sorter.ico" --add-data "sorter.ico;." --name "CaseSorter" sorter_gui.pyw
```
