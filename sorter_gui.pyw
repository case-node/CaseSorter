"""
CASE SORTER v2.0 — Smart File Organizer
Upgraded with interactive dry-run preview table, per-file exclusion, one-click Undo journal,
custom persisted category rules, SHA-256 duplicate detection, date subgrouping,
stale-file quarantine, optional Watch mode, and netrecon-inspired UI.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Optional

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

import case_theme as ct

DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "Installers": [".exe", ".msi", ".bat", ".cmd", ".msix", ".appx"],
    "Archives": [".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".iso"],
    "Images": [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".svg", ".tif", ".tiff", ".heic"],
    "Videos": [".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv"],
    "Audio": [".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus"],
    "Documents": [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".md", ".rtf", ".epub"],
    "Code": [".py", ".pyw", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".json", ".xml", ".yml", ".yaml", ".sql", ".ps1", ".sh"],
    "Fonts": [".ttf", ".otf", ".woff", ".woff2"],
}

IN_PROGRESS_EXTS = {".crdownload", ".part", ".tmp", ".opdownload", ".download", ".partial"}

RULES_FILE = ct.suite_dir() / "sorter_rules.json"
UNDO_FILE = ct.suite_dir() / "sorter_undo.json"


def load_rules() -> dict[str, list[str]]:
    if RULES_FILE.exists():
        try:
            data = json.loads(RULES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data:
                return {str(k): [e.lower() if e.startswith(".") else f".{e.lower()}" for e in v] for k, v in data.items() if isinstance(v, list)}
        except (OSError, json.JSONDecodeError):
            pass
    return {k: list(v) for k, v in DEFAULT_CATEGORIES.items()}


def save_rules(rules: dict[str, list[str]]) -> None:
    try:
        RULES_FILE.write_text(json.dumps(rules, indent=2), encoding="utf-8")
    except OSError:
        pass


def load_undo_journal() -> Optional[dict]:
    if UNDO_FILE.exists():
        try:
            data = json.loads(UNDO_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("moves"):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return None


def save_undo_journal(journal: Optional[dict]) -> None:
    try:
        if journal is None:
            if UNDO_FILE.exists():
                UNDO_FILE.unlink()
        else:
            UNDO_FILE.write_text(json.dumps(journal, indent=2), encoding="utf-8")
    except OSError:
        pass


def safe_destination(dest_dir: Path, filename: str) -> Path:
    target = dest_dir / filename
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    counter = 1
    while True:
        candidate = dest_dir / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def file_sha256(path: Path, max_bytes: int = 16 * 1024 * 1024) -> Optional[str]:
    """Computes SHA-256 digest (reads first/last chunks for huge files for speed)."""
    try:
        size = path.stat().st_size
        h = hashlib.sha256()
        with path.open("rb") as fh:
            if size <= max_bytes:
                while True:
                    chunk = fh.read(262144)
                    if not chunk:
                        break
                    h.update(chunk)
            else:
                h.update(fh.read(2 * 1024 * 1024))
                fh.seek(max(0, size - 2 * 1024 * 1024))
                h.update(fh.read(2 * 1024 * 1024))
                h.update(str(size).encode("ascii"))
        return h.hexdigest()
    except OSError:
        return None


@dataclass
class PlannedFile:
    key: str
    src: Path
    name: str
    size: int
    mtime: float
    age_days: int
    category: str
    dest_rel: str
    dest_dir: Path
    is_stale: bool = False
    is_duplicate: bool = False
    is_in_progress: bool = False
    include: bool = True


# ---------------------------------------------------------------------------
# Rule Editor Dialog (Dark Cyber Modal)
# ---------------------------------------------------------------------------


class RuleDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, title: str, name: str = "", exts: str = ""):
        super().__init__(parent)
        self.result: Optional[tuple[str, list[str]]] = None
        ct.apply_window_chrome(self, title, icon_name="sorter.ico", geometry="440x230", minsize=(400, 220))
        self.transient(parent)
        self.grab_set()

        frame = tk.Frame(self, bg=ct.BG_ELEV, highlightbackground=ct.BLUE, highlightthickness=1, padx=16, pady=14)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        tk.Label(frame, text="CATEGORY FOLDER NAME", bg=ct.BG_ELEV, fg=ct.PURPLE_LIGHT, font=ct.mono_font(self, 7, bold=True)).pack(anchor="w")
        self.name_var = tk.StringVar(value=name)
        e1 = tk.Entry(frame, textvariable=self.name_var, bg=ct.INPUT_BG, fg=ct.TEXT, insertbackground=ct.BLUE, relief=tk.FLAT, font=ct.mono_font(self, 9), highlightbackground=ct.BORDER, highlightthickness=1)
        e1.pack(fill=tk.X, ipady=5, pady=(4, 12))

        tk.Label(frame, text="EXTENSIONS (COMMA-SEPARATED, E.G. .pdf, .docx)", bg=ct.BG_ELEV, fg=ct.PURPLE_LIGHT, font=ct.mono_font(self, 7, bold=True)).pack(anchor="w")
        self.exts_var = tk.StringVar(value=exts)
        e2 = tk.Entry(frame, textvariable=self.exts_var, bg=ct.INPUT_BG, fg=ct.TEXT, insertbackground=ct.BLUE, relief=tk.FLAT, font=ct.mono_font(self, 9), highlightbackground=ct.BORDER, highlightthickness=1)
        e2.pack(fill=tk.X, ipady=5, pady=(4, 14))

        btns = tk.Frame(frame, bg=ct.BG_ELEV)
        btns.pack(fill=tk.X)
        ct.CyberButton(btns, text="CANCEL", variant="ghost", command=self.destroy, padx=12, pady=5).pack(side=tk.RIGHT, padx=(6, 0))
        ct.CyberButton(btns, text="SAVE RULE", variant="primary", command=self._save, padx=14, pady=5).pack(side=tk.RIGHT)

        e1.focus_set()
        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _save(self) -> None:
        cat = self.name_var.get().strip()
        raw = self.exts_var.get().strip()
        if not cat:
            messagebox.showwarning("Invalid Name", "Category folder name cannot be empty.", parent=self)
            return
        exts: list[str] = []
        for token in raw.replace(";", ",").split(","):
            t = token.strip().lower()
            if not t:
                continue
            if not t.startswith("."):
                t = "." + t
            if t not in exts:
                exts.append(t)
        if not exts:
            messagebox.showwarning("Invalid Extensions", "Provide at least one file extension.", parent=self)
            return
        self.result = (cat, exts)
        self.destroy()


# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------


class SorterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        ct.apply_window_chrome(
            root,
            title="CASE SORTER // SMART FILE ORGANIZER",
            icon_name="sorter.ico",
            geometry="1100x750",
            minsize=(900, 620),
        )
        ct.setup_ttk_styles(root)

        self.hints = ct.HintManager(root)
        self.toast = ct.ToastManager(root)

        self.rules: dict[str, list[str]] = load_rules()
        self.planned: list[PlannedFile] = []
        self._busy = False
        self._watching = False
        self._watch_after: Optional[str] = None

        self.folder_var = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.stale_days_var = tk.StringVar(value="30")
        self.quarantine_stale_var = tk.BooleanVar(value=False)
        self.date_subgroup_var = tk.BooleanVar(value=False)
        self.detect_dups_var = tk.BooleanVar(value=True)
        self.move_dups_var = tk.BooleanVar(value=False)

        self._search_var = tk.StringVar(value="")
        self._active_filter = "all"
        self._sort_col = "name"
        self._sort_desc = False
        self._active_tab = "preview"

        self._build_ui()
        self._search_var.trace_add("write", lambda *_: self._refresh_preview_table())
        self._refresh_rules_table()
        self._update_undo_button()
        self.root.after(200, self.start_scan)

    def _build_ui(self) -> None:
        shell = tk.Frame(self.root, bg=ct.BG, padx=14, pady=12)
        shell.pack(fill=tk.BOTH, expand=True)

        # Header
        self.header = ct.CyberHeader(
            shell,
            eyebrow="CASEWARE // SMART FILE ORGANIZER",
            title="CASE SORTER",
            subtitle="Interactive preview, custom rules, duplicate detection & one-click rollback",
            emblem="sorter",
            status_text="READY",
            hints=self.hints,
        )
        self.header.pack(fill=tk.X, pady=(0, 12))

        self.watch_btn = ct.CyberButton(
            self.header.actions_frame,
            text="WATCH: OFF",
            variant="default",
            command=self._toggle_watch,
            padx=9,
            pady=5,
            font_size=7,
        )
        self.watch_btn.pack(side=tk.LEFT, padx=(0, 6))
        self.hints.bind(self.watch_btn, "Folder Watch Mode", "Checks the target folder every 10 seconds and automatically organizes newly settled files (skipping active browser downloads).")

        self.scan_btn = ct.CyberButton(
            self.header.actions_frame,
            text="SCAN / PREVIEW",
            variant="default",
            command=self.start_scan,
            padx=11,
            pady=5,
            font_size=8,
        )
        self.scan_btn.pack(side=tk.LEFT, padx=(0, 6))
        self.hints.bind(self.scan_btn, "Scan & Preview", "Scans the target folder and populates the interactive preview table without moving any files.")

        self.undo_btn = ct.CyberButton(
            self.header.actions_frame,
            text="UNDO LAST",
            variant="ghost",
            command=self.undo_last_sort,
            padx=10,
            pady=5,
            font_size=8,
        )
        self.undo_btn.pack(side=tk.LEFT, padx=(0, 6))
        self.hints.bind(self.undo_btn, "Undo Last Sort", "Safely moves files from your last sort run back to their original folder and removes empty subfolders.")

        self.sort_btn = ct.CyberButton(
            self.header.actions_frame,
            text="SORT NOW",
            variant="primary",
            command=self.start_sort,
            padx=13,
            pady=5,
            font_size=8,
        )
        self.sort_btn.pack(side=tk.LEFT)
        self.hints.bind(self.sort_btn, "Execute Sort", "Moves all checked files in the preview table to their destination folders and saves an Undo journal.")

        # Progress Bar
        self.progress = ct.CyberProgressBar(shell)

        # HUD Cards
        hud = tk.Frame(shell, bg=ct.BG)
        hud.pack(fill=tk.X, pady=(0, 10))
        for i in range(4):
            hud.columnconfigure(i, weight=1, uniform="hud")

        self.card_total = ct.HudCard(hud, "01", "Files Scanned", "0", "0 B total", color="blue")
        self.card_total.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self.card_queued = ct.HudCard(hud, "02", "Queued to Move", "0", "0 excluded / active", color="purple")
        self.card_queued.grid(row=0, column=1, sticky="nsew", padx=(0, 8))

        self.card_stale = ct.HudCard(hud, "03", "Stale Files", "0", "Untouched >= 30d", color="mint")
        self.card_stale.grid(row=0, column=2, sticky="nsew", padx=(0, 8))

        self.card_dups = ct.HudCard(hud, "04", "Exact Duplicates", "0", "SHA-256 verified", color="soft")
        self.card_dups.grid(row=0, column=3, sticky="nsew")

        # Folder & Options Bar
        cfg_box = tk.Frame(shell, bg=ct.SURFACE, highlightbackground=ct.BORDER, highlightthickness=1, padx=12, pady=9)
        cfg_box.pack(fill=tk.X, pady=(0, 10))
        self._cfg_box = cfg_box

        row_dir = tk.Frame(cfg_box, bg=ct.SURFACE)
        row_dir.pack(fill=tk.X, pady=(0, 8))

        tk.Label(row_dir, text="TARGET:", bg=ct.SURFACE, fg=ct.PURPLE_LIGHT, font=ct.mono_font(self.root, 8, bold=True)).pack(side=tk.LEFT, padx=(0, 8))

        self.dir_entry = tk.Entry(
            row_dir,
            textvariable=self.folder_var,
            bg=ct.INPUT_BG,
            fg=ct.TEXT,
            insertbackground=ct.BLUE,
            relief=tk.FLAT,
            font=ct.mono_font(self.root, 9),
            highlightbackground=ct.BORDER,
            highlightthickness=1,
        )
        self.dir_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4, padx=(0, 8))
        self.dir_entry.bind("<Return>", lambda _e: self.start_scan())

        for label, target_p in [
            ("DOWNLOADS", Path.home() / "Downloads"),
            ("DESKTOP", Path.home() / "Desktop"),
            ("DOCUMENTS", Path.home() / "Documents"),
        ]:
            ct.CyberButton(
                row_dir,
                text=label,
                variant="ghost",
                command=lambda p=target_p: self._set_folder(p),
                padx=7,
                pady=3,
                font_size=7,
            ).pack(side=tk.LEFT, padx=(0, 4))

        ct.CyberButton(row_dir, text="BROWSE", variant="default", command=self.browse_folder, padx=9, pady=3, font_size=7).pack(side=tk.LEFT, padx=(4, 4))
        ct.CyberButton(row_dir, text="OPEN", variant="ghost", command=lambda: ct.open_in_explorer(self.folder_var.get()), padx=8, pady=3, font_size=7).pack(side=tk.LEFT)

        row_opts = tk.Frame(cfg_box, bg=ct.SURFACE)
        row_opts.pack(fill=tk.X)

        tk.Label(row_opts, text="STALE DAYS:", bg=ct.SURFACE, fg=ct.TEXT_MUTED, font=ct.mono_font(self.root, 7, bold=True)).pack(side=tk.LEFT, padx=(0, 4))
        stale_spin = tk.Spinbox(
            row_opts,
            from_=1,
            to=3650,
            textvariable=self.stale_days_var,
            width=5,
            bg=ct.INPUT_BG,
            fg=ct.BLUE,
            buttonbackground=ct.SURFACE_2,
            relief=tk.FLAT,
            font=ct.mono_font(self.root, 8, bold=True),
            highlightbackground=ct.BORDER,
            highlightthickness=1,
        )
        stale_spin.pack(side=tk.LEFT, padx=(0, 14))

        cb_q = ttk.Checkbutton(row_opts, text="Quarantine Stale -> _Stale/", variable=self.quarantine_stale_var, style="Cyber.TCheckbutton", command=self.start_scan)
        cb_q.pack(side=tk.LEFT, padx=(0, 12))
        self.hints.bind(cb_q, "Quarantine Stale Files", "Routes untouched files older than the stale threshold into a dedicated _Stale/ subfolder.")

        cb_d = ttk.Checkbutton(row_opts, text="Subgroup by Date (YYYY-MM)", variable=self.date_subgroup_var, style="Cyber.TCheckbutton", command=self.start_scan)
        cb_d.pack(side=tk.LEFT, padx=(0, 12))
        self.hints.bind(cb_d, "Date Subfolders", "Organizes files inside Category/YYYY-MM/ subfolders based on each file's modified date.")

        cb_dup = ttk.Checkbutton(row_opts, text="Detect Duplicates", variable=self.detect_dups_var, style="Cyber.TCheckbutton", command=self.start_scan)
        cb_dup.pack(side=tk.LEFT, padx=(0, 12))
        self.hints.bind(cb_dup, "Exact Duplicate Detection", "Finds identical duplicate files by comparing file size and SHA-256 content hashes.")

        cb_mdup = ttk.Checkbutton(row_opts, text="Move Dups -> _Duplicates/", variable=self.move_dups_var, style="Cyber.TCheckbutton", command=self.start_scan)
        cb_mdup.pack(side=tk.LEFT)
        self.hints.bind(cb_mdup, "Isolate Duplicates", "Moves duplicate copies into a _Duplicates/ folder so you can review and delete them safely.")

        # Main Panel with Tabs
        panel = tk.Frame(shell, bg=ct.SURFACE, highlightbackground=ct.BORDER, highlightthickness=1)
        panel.pack(fill=tk.BOTH, expand=True)
        self._panel = panel

        self.tab_bar = ct.ViewTabBar(
            panel,
            tabs=[
                ("preview", "Preview & Sort"),
                ("rules", "Category Rules"),
                ("log", "Activity Log"),
            ],
            on_change=self._switch_tab,
            hint_text="Click [✓] to toggle file • Double-click to reveal in Explorer",
            hints=self.hints,
            tab_tips={
                "preview": ("Interactive Preview", "Inspect every file's planned destination, stale status, and duplicates before moving."),
                "rules": ("Category Rules", "Customize which file extensions map to each subfolder. Saved automatically."),
                "log": ("Activity Log", "Detailed record of every scan, move, skip, and undo action."),
            },
        )
        self.tab_bar.pack(fill=tk.X)
        tk.Frame(panel, bg=ct.BORDER, height=1).pack(fill=tk.X)

        self.pane_wrap = tk.Frame(panel, bg=ct.SURFACE)
        self.pane_wrap.pack(fill=tk.BOTH, expand=True)

        self._build_preview_pane()
        self._build_rules_pane()
        self._build_log_pane()
        self._switch_tab("preview")

    def _build_preview_pane(self) -> None:
        pane = tk.Frame(self.pane_wrap, bg=ct.SURFACE)
        self.pane_preview = pane

        ctrl = tk.Frame(pane, bg=ct.SURFACE, padx=12, pady=9)
        ctrl.pack(fill=tk.X)

        search = ct.CyberSearchBox(ctrl, self._search_var, placeholder="Filter filename, extension, or destination...")
        search.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        self.chips = ct.FilterChipBar(
            ctrl,
            chips=[
                ("all", "All"),
                ("stale", "Stale"),
                ("dups", "Duplicates"),
                ("Installers", "Installers"),
                ("Archives", "Archives"),
                ("Images", "Images"),
                ("Documents", "Docs"),
                ("Other", "Other"),
            ],
            on_change=self._on_filter_change,
            bg=ct.SURFACE,
            alert_keys={"stale", "dups"},
        )
        self.chips.pack(side=tk.LEFT)

        sub_ctrl = tk.Frame(pane, bg=ct.BG_ELEV, padx=12, pady=6)
        sub_ctrl.pack(fill=tk.X)
        tk.Frame(pane, bg=ct.BORDER, height=1).pack(fill=tk.X)

        ct.CyberButton(sub_ctrl, text="INCLUDE VISIBLE", variant="ghost", command=lambda: self._toggle_visible(True), padx=8, pady=3, font_size=7).pack(side=tk.LEFT, padx=(0, 5))
        ct.CyberButton(sub_ctrl, text="EXCLUDE VISIBLE", variant="ghost", command=lambda: self._toggle_visible(False), padx=8, pady=3, font_size=7).pack(side=tk.LEFT, padx=(0, 5))
        self.preview_count_lbl = tk.Label(sub_ctrl, text="0 files", bg=ct.BG_ELEV, fg=ct.PURPLE_LIGHT, font=ct.mono_font(self.root, 7, bold=True))
        self.preview_count_lbl.pack(side=tk.RIGHT)

        table_box = tk.Frame(pane, bg=ct.SURFACE, padx=12, pady=10)
        table_box.pack(fill=tk.BOTH, expand=True)

        cols = [
            ("inc", "ON", 46, "center"),
            ("name", "File Name", 280, "w"),
            ("cat", "Category", 105, "center"),
            ("size", "Size", 95, "e"),
            ("age", "Age", 75, "e"),
            ("flags", "Flags", 115, "center"),
            ("dest", "Planned Destination", 260, "w"),
        ]
        wrap, self.tree = ct.make_cyber_treeview(table_box, cols, height=13)
        wrap.pack(fill=tk.BOTH, expand=True)

        for cid, _, _, _ in cols:
            if cid != "inc":
                self.tree.heading(cid, command=lambda c=cid: self._sort_by(c))

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", self._on_tree_space)
        self.tree.bind("<Double-1>", self._reveal_selected_file)

    def _build_rules_pane(self) -> None:
        pane = tk.Frame(self.pane_wrap, bg=ct.SURFACE, padx=12, pady=10)
        self.pane_rules = pane

        bar = tk.Frame(pane, bg=ct.SURFACE)
        bar.pack(fill=tk.X, pady=(0, 8))
        tk.Label(bar, text="EXTENSION-TO-FOLDER MAPPING RULES", bg=ct.SURFACE, fg=ct.PURPLE_LIGHT, font=ct.mono_font(self.root, 8, bold=True)).pack(side=tk.LEFT)

        ct.CyberButton(bar, text="RESET DEFAULTS", variant="ghost", command=self._reset_rules, padx=8, pady=4, font_size=7).pack(side=tk.RIGHT, padx=(6, 0))
        ct.CyberButton(bar, text="DELETE RULE", variant="danger", command=self._delete_rule, padx=8, pady=4, font_size=7).pack(side=tk.RIGHT, padx=(6, 0))
        ct.CyberButton(bar, text="EDIT RULE", variant="default", command=self._edit_rule, padx=8, pady=4, font_size=7).pack(side=tk.RIGHT, padx=(6, 0))
        ct.CyberButton(bar, text="+ ADD RULE", variant="primary", command=self._add_rule, padx=10, pady=4, font_size=7).pack(side=tk.RIGHT)

        cols = [
            ("cat", "Category Folder", 180, "w"),
            ("count", "Ext Count", 90, "center"),
            ("path", "Matched Extensions", 620, "w"),
        ]
        wrap, self.rules_tree = ct.make_cyber_treeview(pane, cols, height=13)
        wrap.pack(fill=tk.BOTH, expand=True)
        self.rules_tree.bind("<Double-1>", lambda _e: self._edit_rule())

    def _build_log_pane(self) -> None:
        pane = tk.Frame(self.pane_wrap, bg=ct.SURFACE, padx=12, pady=10)
        self.pane_log = pane

        bar = tk.Frame(pane, bg=ct.SURFACE)
        bar.pack(fill=tk.X, pady=(0, 8))
        tk.Label(bar, text="SORTER ACTIVITY LOG", bg=ct.SURFACE, fg=ct.PURPLE_LIGHT, font=ct.mono_font(self.root, 8, bold=True)).pack(side=tk.LEFT)
        ct.CyberButton(bar, text="CLEAR LOG", variant="ghost", command=self._clear_log, padx=8, pady=3, font_size=7).pack(side=tk.RIGHT)

        self.log_box = scrolledtext.ScrolledText(
            pane,
            state=tk.DISABLED,
            font=ct.mono_font(self.root, 9),
            wrap=tk.WORD,
            bg=ct.INPUT_BG,
            fg=ct.TEXT,
            insertbackground=ct.BLUE,
            selectbackground=ct.SURFACE_HOVER,
            selectforeground=ct.BLUE,
            relief=tk.FLAT,
            highlightbackground=ct.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        self.log_box.pack(fill=tk.BOTH, expand=True)
        self.log_box.tag_configure("INFO", foreground=ct.BLUE_MID)
        self.log_box.tag_configure("OK", foreground=ct.MINT)
        self.log_box.tag_configure("WARN", foreground=ct.AMBER)
        self.log_box.tag_configure("ALERT", foreground=ct.ALERT)
        self.log_box.tag_configure("HEAD", foreground=ct.PURPLE_LIGHT, font=ct.mono_font(self.root, 9, bold=True))

    def _switch_tab(self, key: str) -> None:
        self._active_tab = key
        for p in (self.pane_preview, self.pane_rules, self.pane_log):
            p.pack_forget()
        if key == "preview":
            self.pane_preview.pack(fill=tk.BOTH, expand=True)
        elif key == "rules":
            self.pane_rules.pack(fill=tk.BOTH, expand=True)
        else:
            self.pane_log.pack(fill=tk.BOTH, expand=True)

    # -----------------------------------------------------------------------
    # Folder & Rule Actions
    # -----------------------------------------------------------------------

    def _set_folder(self, path: Path) -> None:
        self.folder_var.set(str(path))
        self.start_scan()

    def browse_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.folder_var.get())
        if chosen:
            self.folder_var.set(chosen)
            self.start_scan()

    def _get_category(self, ext: str) -> str:
        ext_l = ext.lower()
        for cat, exts in self.rules.items():
            if ext_l in exts:
                return cat
        return "Other"

    def _stale_days(self) -> int:
        try:
            return max(1, int(self.stale_days_var.get()))
        except ValueError:
            return 30

    def _refresh_rules_table(self) -> None:
        self.rules_tree.delete(*self.rules_tree.get_children())
        for idx, (cat, exts) in enumerate(sorted(self.rules.items())):
            tag = "even" if idx % 2 == 0 else "odd"
            self.rules_tree.insert("", tk.END, iid=cat, values=(cat, len(exts), ", ".join(sorted(exts))), tags=(tag,))

    def _add_rule(self) -> None:
        dlg = RuleDialog(self.root, "Add Category Rule")
        self.root.wait_window(dlg)
        if dlg.result:
            cat, exts = dlg.result
            self.rules[cat] = exts
            save_rules(self.rules)
            self._refresh_rules_table()
            self.toast.show(f"Saved rule: {cat}", ct.MINT)
            self.start_scan()

    def _edit_rule(self) -> None:
        sel = self.rules_tree.selection()
        if not sel:
            self.toast.show("Select a rule row to edit", ct.AMBER)
            return
        cat = sel[0]
        exts_str = ", ".join(self.rules.get(cat, []))
        dlg = RuleDialog(self.root, f"Edit Rule — {cat}", name=cat, exts=exts_str)
        self.root.wait_window(dlg)
        if dlg.result:
            new_cat, new_exts = dlg.result
            if new_cat != cat and cat in self.rules:
                del self.rules[cat]
            self.rules[new_cat] = new_exts
            save_rules(self.rules)
            self._refresh_rules_table()
            self.toast.show(f"Updated rule: {new_cat}", ct.BLUE)
            self.start_scan()

    def _delete_rule(self) -> None:
        sel = self.rules_tree.selection()
        if not sel:
            return
        cat = sel[0]
        if messagebox.askyesno("Delete Rule", f"Remove category rule '{cat}'? Matching files will fall into 'Other'."):
            self.rules.pop(cat, None)
            save_rules(self.rules)
            self._refresh_rules_table()
            self.toast.show(f"Deleted rule: {cat}", ct.PURPLE_LIGHT)
            self.start_scan()

    def _reset_rules(self) -> None:
        if messagebox.askyesno("Reset Rules", "Restore all default file category rules?"):
            self.rules = {k: list(v) for k, v in DEFAULT_CATEGORIES.items()}
            save_rules(self.rules)
            self._refresh_rules_table()
            self.toast.show("Restored default category rules", ct.BLUE)
            self.start_scan()

    # -----------------------------------------------------------------------
    # Logging & Undo State
    # -----------------------------------------------------------------------

    def _log(self, tag: str, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")

        def _append() -> None:
            self.log_box.configure(state=tk.NORMAL)
            self.log_box.insert(tk.END, f"[{ts}] ", "HEAD")
            self.log_box.insert(tk.END, message + "\n", tag)
            self.log_box.see(tk.END)
            self.log_box.configure(state=tk.DISABLED)

        self.root.after(0, _append)

    def _clear_log(self) -> None:
        self.log_box.configure(state=tk.NORMAL)
        self.log_box.delete("1.0", tk.END)
        self.log_box.configure(state=tk.DISABLED)

    def _update_undo_button(self) -> None:
        journal = load_undo_journal()
        if journal and journal.get("moves"):
            cnt = len(journal["moves"])
            self.undo_btn.set_text(f"UNDO ({cnt})")
            self.undo_btn.set_variant("default")
            self.undo_btn.set_enabled(not self._busy)
        else:
            self.undo_btn.set_text("UNDO LAST")
            self.undo_btn.set_variant("ghost")
            self.undo_btn.set_enabled(False)

    # -----------------------------------------------------------------------
    # Scan / Preview
    # -----------------------------------------------------------------------

    def _set_busy(self, busy: bool, status_text: str = "READY", tone: str = "mint") -> None:
        self._busy = busy
        self.scan_btn.set_enabled(not busy)
        self.sort_btn.set_enabled(not busy)
        self._update_undo_button()
        self.header.set_status(status_text, tone=tone, busy=busy)
        if busy:
            self.progress.pack(fill=tk.X, pady=(0, 8), before=self._cfg_box)
        else:
            self.progress.pack_forget()

    def start_scan(self) -> None:
        if self._busy:
            return
        target = Path(self.folder_var.get().strip())
        if not target.exists() or not target.is_dir():
            self.toast.show("Target folder not found", ct.ALERT)
            self._log("ALERT", f"Folder not found: {target}")
            return
        self._set_busy(True, "SCANNING", tone="purple")
        opts = {
            "stale_days": self._stale_days(),
            "quarantine_stale": self.quarantine_stale_var.get(),
            "date_subgroup": self.date_subgroup_var.get(),
            "detect_dups": self.detect_dups_var.get(),
            "move_dups": self.move_dups_var.get(),
        }
        threading.Thread(target=self._worker_scan, args=(target, opts), daemon=True).start()

    def _worker_scan(self, target: Path, opts: dict) -> None:
        now = time.time()
        stale_days = opts["stale_days"]
        entries: list[Path] = []
        try:
            entries = [p for p in target.iterdir() if p.is_file()]
        except OSError as e:
            self._log("ALERT", f"Cannot list {target}: {e}")

        # Group by size first for fast duplicate detection
        by_size: dict[int, list[Path]] = {}
        stats_cache: dict[Path, os.stat_result] = {}
        for p in entries:
            try:
                st = p.stat()
                stats_cache[p] = st
                if opts["detect_dups"] and st.st_size > 0:
                    by_size.setdefault(st.st_size, []).append(p)
            except OSError:
                continue

        dup_paths: set[Path] = set()
        if opts["detect_dups"]:
            candidates = [grp for grp in by_size.values() if len(grp) > 1]
            total_c = max(1, len(candidates))
            for idx, grp in enumerate(candidates, start=1):
                self.root.after(0, lambda p=(idx / total_c) * 60: self.progress.update_progress(p, "Hashing duplicate candidates..."))
                # Sort oldest first so the original is kept and newer copies are flagged as duplicates
                grp.sort(key=lambda x: stats_cache[x].st_mtime)
                seen_hashes: set[str] = set()
                for fp in grp:
                    digest = file_sha256(fp)
                    if digest is None:
                        continue
                    if digest in seen_hashes:
                        dup_paths.add(fp)
                    else:
                        seen_hashes.add(digest)

        planned: list[PlannedFile] = []
        total_e = max(1, len(entries))
        for idx, fp in enumerate(entries, start=1):
            if idx % 10 == 0 or idx == total_e:
                pct = 60 + (idx / total_e) * 40
                self.root.after(0, lambda p=pct: self.progress.update_progress(p, "Building sort plan..."))
            st = stats_cache.get(fp)
            if st is None:
                continue
            age_d = int(max(0, (now - st.st_mtime) // 86400))
            in_prog = fp.suffix.lower() in IN_PROGRESS_EXTS
            is_stale = age_d >= stale_days
            is_dup = fp in dup_paths
            cat = self._get_category(fp.suffix)

            if is_dup and opts["move_dups"]:
                rel_dir = Path("_Duplicates")
            elif is_stale and opts["quarantine_stale"]:
                rel_dir = Path("_Stale") / cat
            elif opts["date_subgroup"]:
                ym = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m")
                rel_dir = Path(cat) / ym
            else:
                rel_dir = Path(cat)

            dest_dir = target / rel_dir
            planned.append(
                PlannedFile(
                    key=str(fp),
                    src=fp,
                    name=fp.name,
                    size=st.st_size,
                    mtime=st.st_mtime,
                    age_days=age_d,
                    category=cat,
                    dest_rel=str(rel_dir).replace("\\", "/") + "/",
                    dest_dir=dest_dir,
                    is_stale=is_stale,
                    is_duplicate=is_dup,
                    is_in_progress=in_prog,
                    include=(not in_prog),
                )
            )

        def _finish() -> None:
            self.planned = planned
            self._set_busy(False, "WATCHING" if self._watching else "READY", tone="blue" if self._watching else "mint")
            self._refresh_preview_table()
            self._update_hud()

        self.root.after(0, _finish)

    # -----------------------------------------------------------------------
    # Preview Table Filtering, Sorting & Selection
    # -----------------------------------------------------------------------

    def _on_filter_change(self, key: str) -> None:
        self._active_filter = key
        self._refresh_preview_table()

    def _filtered_files(self) -> list[PlannedFile]:
        q = self._search_var.get().strip().lower()
        out: list[PlannedFile] = []
        for f in self.planned:
            if self._active_filter == "stale" and not f.is_stale:
                continue
            elif self._active_filter == "dups" and not f.is_duplicate:
                continue
            elif self._active_filter not in ("all", "stale", "dups") and f.category != self._active_filter:
                continue
            if q:
                if q not in f.name.lower() and q not in f.category.lower() and q not in f.dest_rel.lower():
                    continue
            out.append(f)

        key_map = {
            "name": lambda f: f.name.lower(),
            "cat": lambda f: f.category.lower(),
            "size": lambda f: f.size,
            "age": lambda f: f.age_days,
            "flags": lambda f: (f.is_duplicate, f.is_stale, f.is_in_progress),
            "dest": lambda f: f.dest_rel.lower(),
        }
        out.sort(key=key_map.get(self._sort_col, lambda f: f.name.lower()), reverse=self._sort_desc)
        return out

    def _sort_by(self, col: str) -> None:
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = col in ("size", "age")
        self._refresh_preview_table()

    def _refresh_preview_table(self) -> None:
        self.tree.delete(*self.tree.get_children())
        visible = self._filtered_files()
        self.preview_count_lbl.configure(text=f"{len(visible)} / {len(self.planned)} files")

        for idx, f in enumerate(visible):
            flags: list[str] = []
            if f.is_in_progress:
                flags.append("ACTIVE DL")
            if f.is_duplicate:
                flags.append("DUP")
            if f.is_stale:
                flags.append("STALE")
            flag_txt = " | ".join(flags) if flags else "OK"

            tags = ["even" if idx % 2 == 0 else "odd"]
            if not f.include or f.is_in_progress:
                tags.append("muted")
            elif f.is_duplicate:
                tags.append("alert")
            elif f.is_stale:
                tags.append("amber")

            self.tree.insert(
                "",
                tk.END,
                iid=f.key,
                values=(
                    "[✓]" if f.include else "[ ]",
                    f.name,
                    f.category,
                    ct.format_bytes(f.size),
                    f"{f.age_days}d",
                    flag_txt,
                    f.dest_rel,
                ),
                tags=tuple(tags),
            )

    def _find_planned(self, key: str) -> Optional[PlannedFile]:
        for f in self.planned:
            if f.key == key:
                return f
        return None

    def _on_tree_click(self, event: tk.Event) -> None:
        if self.tree.identify("region", event.x, event.y) != "cell":
            return
        col = self.tree.identify_column(event.x)
        iid = self.tree.identify_row(event.y)
        if col == "#1" and iid:
            pf = self._find_planned(iid)
            if pf:
                pf.include = not pf.include
                self._refresh_preview_table()
                self._update_hud()

    def _on_tree_space(self, _e=None) -> None:
        for iid in self.tree.selection():
            pf = self._find_planned(iid)
            if pf:
                pf.include = not pf.include
        self._refresh_preview_table()
        self._update_hud()

    def _toggle_visible(self, state: bool) -> None:
        for f in self._filtered_files():
            if not f.is_in_progress:
                f.include = state
        self._refresh_preview_table()
        self._update_hud()

    def _reveal_selected_file(self, _e=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        pf = self._find_planned(sel[0])
        if pf and pf.src.exists():
            ct.open_in_explorer(pf.src, select_file=True)

    def _update_hud(self) -> None:
        total_n = len(self.planned)
        total_b = sum(f.size for f in self.planned)
        queued = [f for f in self.planned if f.include]
        excluded = total_n - len(queued)
        stale_n = sum(1 for f in self.planned if f.is_stale)
        dup_n = sum(1 for f in self.planned if f.is_duplicate)
        dup_b = sum(f.size for f in self.planned if f.is_duplicate)

        self.card_total.set(f"{total_n:,}", f"{ct.format_bytes(total_b)} total", color="blue")
        self.card_queued.set(f"{len(queued):,}", f"{excluded} excluded / active DL", color="purple")
        self.card_stale.set(
            f"{stale_n:,}",
            f"Untouched >= {self._stale_days()}d",
            color="alert" if stale_n > 0 else "mint",
            alert_hot=(stale_n > 0),
        )
        self.card_dups.set(
            f"{dup_n:,}",
            f"{ct.format_bytes(dup_b)} duplicate size" if dup_n else "No duplicates detected",
            color="alert" if dup_n > 0 else "soft",
            alert_hot=(dup_n > 0),
        )

    # -----------------------------------------------------------------------
    # Sort Execution & Undo
    # -----------------------------------------------------------------------

    def start_sort(self, silent_watch: bool = False) -> None:
        if self._busy:
            return
        to_move = [f for f in self.planned if f.include and f.src.exists()]
        if not to_move:
            if not silent_watch:
                self.toast.show("No files queued to move", ct.AMBER)
            return
        if not silent_watch:
            if not messagebox.askyesno(
                "Confirm Sort",
                f"Organize {len(to_move)} file(s) inside:\n{self.folder_var.get()}\n\nYou can reverse this anytime using UNDO LAST.",
            ):
                return
            self._switch_tab("log")

        self._set_busy(True, "SORTING", tone="purple")
        threading.Thread(target=self._worker_sort, args=(to_move, silent_watch), daemon=True).start()

    def _worker_sort(self, to_move: list[PlannedFile], silent_watch: bool) -> None:
        self._log("HEAD", f"=== CASE SORTER v{ct.VERSION} :: SORTING {len(to_move)} FILE(S) ===")
        moves_record: list[dict[str, str]] = []
        created_dirs: list[str] = []
        skipped = 0
        total = max(1, len(to_move))

        for idx, f in enumerate(to_move, start=1):
            pct = (idx / total) * 100.0
            self.root.after(0, lambda p=pct, n=f.name: self.progress.update_progress(p, f"Moving {n}..."))
            try:
                if not f.dest_dir.exists():
                    f.dest_dir.mkdir(parents=True, exist_ok=True)
                    created_dirs.append(str(f.dest_dir))
                dest_path = safe_destination(f.dest_dir, f.name)
                shutil.move(str(f.src), str(dest_path))
                moves_record.append({"src": str(f.src), "dst": str(dest_path)})
                self._log("OK", f"[MOVED]   {f.name}  ->  {f.dest_rel}{dest_path.name}")
            except (PermissionError, OSError) as e:
                skipped += 1
                self._log("WARN", f"[SKIPPED] {f.name} ({e})")

        if moves_record:
            save_undo_journal(
                {
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "folder": self.folder_var.get(),
                    "moves": moves_record,
                    "created_dirs": created_dirs,
                }
            )

        self._log("HEAD", f"=== DONE :: Moved {len(moves_record)} file(s), {skipped} skipped ===\n")

        def _finish() -> None:
            self._set_busy(False, "WATCHING" if self._watching else "READY", tone="blue" if self._watching else "mint")
            self._update_undo_button()
            if moves_record:
                self.toast.show(f"Organized {len(moves_record)} file(s)", ct.MINT)
            self.start_scan()

        self.root.after(0, _finish)

    def undo_last_sort(self) -> None:
        if self._busy:
            return
        journal = load_undo_journal()
        if not journal or not journal.get("moves"):
            self.toast.show("No sort operation to undo", ct.AMBER)
            return
        moves = journal["moves"]
        if not messagebox.askyesno(
            "Undo Last Sort",
            f"Restore {len(moves)} file(s) from {journal.get('timestamp', 'last run')} back to their original paths?",
        ):
            return

        self._switch_tab("log")
        self._set_busy(True, "UNDOING", tone="amber")
        threading.Thread(target=self._worker_undo, args=(journal,), daemon=True).start()

    def _worker_undo(self, journal: dict) -> None:
        moves = journal.get("moves", [])
        self._log("HEAD", f"=== CASE SORTER :: UNDOING {len(moves)} MOVE(S) ===")
        restored = 0
        failed = 0

        for idx, rec in enumerate(reversed(moves), start=1):
            pct = (idx / max(1, len(moves))) * 100.0
            dst = Path(rec["dst"])
            orig = Path(rec["src"])
            self.root.after(0, lambda p=pct, n=dst.name: self.progress.update_progress(p, f"Restoring {n}..."))
            if not dst.exists():
                self._log("WARN", f"[MISSING] {dst} (already moved or deleted)")
                failed += 1
                continue
            try:
                orig.parent.mkdir(parents=True, exist_ok=True)
                target_back = safe_destination(orig.parent, orig.name)
                shutil.move(str(dst), str(target_back))
                restored += 1
                self._log("OK", f"[RESTORED] {dst.name}  ->  {target_back.parent.name}/{target_back.name}")
            except OSError as e:
                failed += 1
                self._log("ALERT", f"[ERROR]   {dst.name}: {e}")

        # Clean up empty created directories (deepest first)
        for d_str in sorted(set(journal.get("created_dirs", [])), key=len, reverse=True):
            d = Path(d_str)
            try:
                if d.exists() and d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
            except OSError:
                pass

        save_undo_journal(None)
        self._log("HEAD", f"=== UNDO COMPLETE :: Restored {restored}, failed/missing {failed} ===\n")

        def _finish() -> None:
            self._set_busy(False, "WATCHING" if self._watching else "READY", tone="blue" if self._watching else "mint")
            self._update_undo_button()
            self.toast.show(f"Restored {restored} file(s)", ct.MINT)
            self.start_scan()

        self.root.after(0, _finish)

    # -----------------------------------------------------------------------
    # Watch Folder Mode
    # -----------------------------------------------------------------------

    def _toggle_watch(self) -> None:
        self._watching = not self._watching
        if self._watching:
            self.watch_btn.set_text("WATCH: ON")
            self.watch_btn.set_variant("active")
            self.header.set_status("WATCHING", tone="blue", busy=False)
            self.toast.show("Folder Watch active (checks every 10s)", ct.BLUE)
            self._schedule_watch()
        else:
            self.watch_btn.set_text("WATCH: OFF")
            self.watch_btn.set_variant("default")
            self.header.set_status("READY", tone="mint", busy=False)
            if self._watch_after is not None:
                try:
                    self.root.after_cancel(self._watch_after)
                except tk.TclError:
                    pass
                self._watch_after = None
            self.toast.show("Folder Watch stopped", ct.PURPLE_LIGHT)

    def _schedule_watch(self) -> None:
        if not self._watching or not self.root.winfo_exists():
            return
        self._watch_after = self.root.after(10000, self._watch_tick)

    def _watch_tick(self) -> None:
        if not self._watching or not self.root.winfo_exists():
            return
        if not self._busy:
            target = Path(self.folder_var.get().strip())
            if target.exists() and target.is_dir():
                now = time.time()
                # Only auto-sort settled files (untouched for >= 5 seconds, not active download temp)
                settled = []
                try:
                    for fp in target.iterdir():
                        if not fp.is_file() or fp.suffix.lower() in IN_PROGRESS_EXTS:
                            continue
                        st = fp.stat()
                        if now - st.st_mtime >= 5.0:
                            cat = self._get_category(fp.suffix)
                            dest_dir = target / cat
                            settled.append(
                                PlannedFile(
                                    key=str(fp),
                                    src=fp,
                                    name=fp.name,
                                    size=st.st_size,
                                    mtime=st.st_mtime,
                                    age_days=int((now - st.st_mtime) // 86400),
                                    category=cat,
                                    dest_rel=f"{cat}/",
                                    dest_dir=dest_dir,
                                    include=True,
                                )
                            )
                except OSError:
                    settled = []
                if settled:
                    self.planned = settled
                    self.start_sort(silent_watch=True)
        self._schedule_watch()


if __name__ == "__main__":
    root = tk.Tk()
    app = SorterApp(root)
    root.mainloop()
