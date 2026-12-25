# CASE SORTER v2.0

A zero-dependency Windows file organizer built with Python's standard library and Tkinter. Upgraded with a `netrecon`-inspired neon cyan & purple cyber-ops UI, interactive preview table, one-click Undo rollback, custom category rules, SHA-256 duplicate detection, and optional Watch mode.

## What's New in v2.0

* **Neon Cyber-Ops UI (`netrecon` Style):** Windows 10/11 dark DWM titlebar, 4 bracketed HUD cards (Files Scanned, Queued to Move, Stale Files, Exact Duplicates), segmented view tabs (`Preview & Sort`, `Category Rules`, `Activity Log`), quick-filter chips, and toggleable plain-English hover hints.
* **Interactive Preview & Per-File Toggling:** Review every file's planned destination, size, age, and flags before moving—and exclude individual files with a click.
* **One-Click Undo Rollback:** Every sort writes a persistent move journal (`sorter_undo.json`) so you can safely restore files to their original locations and remove empty created folders anytime.
* **Customizable Category Rules:** Add, edit, or delete extension-to-folder mappings right in the UI (`sorter_rules.json`), with one-click Reset Defaults.
* **SHA-256 Duplicate Detection:** Identifies exact duplicate files by size + content hash, with an option to isolate copies into `_Duplicates/`.
* **Stale Quarantine & Date Subgrouping:** Configurable stale-day threshold with optional routing into `_Stale/` and optional `Category/YYYY-MM/` date subfolders.
* **Folder Watch Mode:** Optional background watcher that organizes newly settled files every 10 seconds while safely skipping in-progress browser downloads (`.crdownload`, `.part`, `.tmp`).

## Requirements

* Windows 10 / 11
* Python 3.12+ (Standard Library only)

## Run from Source

Keep `sorter_gui.pyw` and `case_theme.py` in the same folder:

```powershell
py sorter_gui.pyw
```

## Build Standalone Executable

Requires `pyinstaller` (`py -m pip install pyinstaller`):

```powershell
py -m PyInstaller --onefile --windowed --icon="sorter.ico" --add-data "sorter.ico;." --hidden-import case_theme --name "CaseSorter" sorter_gui.pyw
```
