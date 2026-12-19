import shutil
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, scrolledtext, ttk

# Dark Cyan Cyberpunk Palette
BG_MAIN = "#080d14"
BG_PANEL = "#0e1724"
BG_INPUT = "#060a10"
CYAN = "#00f0ff"
CYAN_DIM = "#0099aa"
CYAN_HOVER = "#162a3d"
TEXT_MAIN = "#d8f8ff"
TEXT_MUTED = "#6b8b9e"

CATEGORIES: dict[str, set[str]] = {
    "Installers": {".exe", ".msi", ".bat", ".cmd"},
    "Archives": {".zip", ".7z", ".rar", ".tar", ".gz", ".iso"},
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".svg"},
    "Videos": {".mp4", ".mkv", ".avi", ".mov", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".ogg", ".m4a"},
    "Documents": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".md"},
    "Code": {".py", ".pyw", ".js", ".html", ".css", ".json", ".xml", ".yml", ".yaml"},
}

STALE_DAYS = 30


def get_category(ext: str) -> str:
    ext = ext.lower()
    for folder, extensions in CATEGORIES.items():
        if ext in extensions:
            return folder
    return "Other"


def safe_destination(dest_dir: Path, filename: str) -> Path:
    """Avoids overwriting existing files by appending _1, _2, etc."""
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


class SorterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("CASE SORTER")
        self.root.geometry("620x540")
        self.root.minsize(540, 460)
        self.root.configure(bg=BG_MAIN)

        self.folder_var = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.flag_stale_var = tk.BooleanVar(value=True)

        self._setup_styles()
        self._build_ui()

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BG_MAIN)
        style.configure(
            "Cyber.TLabelframe",
            background=BG_PANEL,
            bordercolor=CYAN_DIM,
            borderwidth=1,
        )
        style.configure(
            "Cyber.TLabelframe.Label",
            background=BG_MAIN,
            foreground=CYAN,
            font=("Consolas", 10, "bold"),
        )
        style.configure(
            "Cyber.TCheckbutton",
            background=BG_PANEL,
            foreground=TEXT_MAIN,
            font=("Segoe UI", 9),
            indicatorcolor=BG_INPUT,
            indicatorrelief=tk.FLAT,
        )
        style.map(
            "Cyber.TCheckbutton",
            background=[("active", BG_PANEL)],
            foreground=[("active", CYAN)],
            indicatorcolor=[("selected", CYAN)],
        )
        style.configure(
            "Cyber.TButton",
            background=BG_PANEL,
            foreground=CYAN,
            bordercolor=CYAN,
            borderwidth=1,
            font=("Consolas", 10, "bold"),
            padding=(10, 7),
        )
        style.map(
            "Cyber.TButton",
            background=[("active", CYAN_HOVER), ("disabled", BG_INPUT)],
            foreground=[("active", "#ffffff"), ("disabled", TEXT_MUTED)],
        )

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=14)
        main.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            main,
            text="CASE SORTER // DOWNLOADS ORGANIZER",
            bg=BG_MAIN,
            fg=CYAN,
            font=("Consolas", 13, "bold"),
        ).pack(anchor=tk.W, pady=(0, 10))

        # Folder picker
        dir_frame = ttk.LabelFrame(main, text=" TARGET FOLDER ", style="Cyber.TLabelframe", padding=10)
        dir_frame.pack(fill=tk.X, pady=(0, 10))

        entry = tk.Entry(
            dir_frame,
            textvariable=self.folder_var,
            bg=BG_INPUT,
            fg=TEXT_MAIN,
            insertbackground=CYAN,
            relief=tk.FLAT,
            font=("Consolas", 9),
        )
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8), ipady=4)

        ttk.Button(dir_frame, text="Browse", style="Cyber.TButton", command=self.browse_folder).pack(
            side=tk.RIGHT
        )

        # Options
        opt_frame = ttk.LabelFrame(main, text=" OPTIONS ", style="Cyber.TLabelframe", padding=8)
        opt_frame.pack(fill=tk.X, pady=(0, 10))

        ttk.Checkbutton(
            opt_frame,
            text=f"Flag files untouched for {STALE_DAYS}+ days in the log",
            variable=self.flag_stale_var,
            style="Cyber.TCheckbutton",
        ).pack(anchor=tk.W)

        # Action buttons
        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill=tk.X, pady=(0, 10))

        self.preview_btn = ttk.Button(
            btn_frame, text="[ DRY RUN / PREVIEW ]", style="Cyber.TButton", command=lambda: self.start_sort(True)
        )
        self.preview_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 6))

        self.sort_btn = ttk.Button(
            btn_frame, text="[ SORT NOW ]", style="Cyber.TButton", command=lambda: self.start_sort(False)
        )
        self.sort_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(6, 0))

        # Log
        log_frame = ttk.LabelFrame(main, text=" SORT LOG ", style="Cyber.TLabelframe", padding=6)
        log_frame.pack(fill=tk.BOTH, expand=True)

        self.log_box = scrolledtext.ScrolledText(
            log_frame,
            state=tk.DISABLED,
            font=("Consolas", 9),
            wrap=tk.WORD,
            bg=BG_INPUT,
            fg=CYAN,
            relief=tk.FLAT,
            borderwidth=0,
        )
        self.log_box.pack(fill=tk.BOTH, expand=True)

    def browse_folder(self):
        chosen = filedialog.askdirectory(initialdir=self.folder_var.get())
        if chosen:
            self.folder_var.set(chosen)

    def log(self, msg: str):
        def _append():
            self.log_box.config(state=tk.NORMAL)
            self.log_box.insert(tk.END, msg + "\n")
            self.log_box.see(tk.END)
            self.log_box.config(state=tk.DISABLED)

        self.root.after(0, _append)

    def clear_log(self):
        self.log_box.config(state=tk.NORMAL)
        self.log_box.delete("1.0", tk.END)
        self.log_box.config(state=tk.DISABLED)

    def set_buttons(self, enabled: bool):
        state = tk.NORMAL if enabled else tk.DISABLED
        self.root.after(0, lambda: self.preview_btn.config(state=state))
        self.root.after(0, lambda: self.sort_btn.config(state=state))

    def start_sort(self, dry_run: bool):
        self.clear_log()
        self.set_buttons(False)
        threading.Thread(target=self._run_sort, args=(dry_run,), daemon=True).start()

    def _run_sort(self, dry_run: bool):
        target = Path(self.folder_var.get())
        if not target.exists():
            self.log(f"ERROR: Folder not found -> {target}")
            self.set_buttons(True)
            return

        mode = "DRY RUN" if dry_run else "SORTING"
        self.log(f"=== CASE SORTER :: {mode} ({target}) ===\n")

        now = time.time()
        stale_cutoff = STALE_DAYS * 86400
        moved = 0
        stale_files = []

        for item in target.iterdir():
            if not item.is_file():
                continue

            age_seconds = now - item.stat().st_mtime
            if self.flag_stale_var.get() and age_seconds > stale_cutoff:
                stale_files.append((item.name, int(age_seconds // 86400)))

            category = get_category(item.suffix)
            dest_dir = target / category
            dest_path = safe_destination(dest_dir, item.name)

            if dry_run:
                self.log(f"[WOULD MOVE] {item.name}  ->  {category}/")
                moved += 1
            else:
                try:
                    dest_dir.mkdir(exist_ok=True)
                    shutil.move(str(item), str(dest_path))
                    self.log(f"[MOVED]      {item.name}  ->  {category}/{dest_path.name}")
                    moved += 1
                except (PermissionError, OSError) as e:
                    self.log(f"[SKIPPED]    {item.name} ({e})")

        if stale_files:
            self.log(f"\n--- STALE FILES ({STALE_DAYS}+ DAYS OLD) ---")
            for name, days in stale_files:
                self.log(f"  * {name} ({days} days old)")

        action = "Would organize" if dry_run else "Organized"
        self.log(f"\n=== DONE :: {action} {moved} file(s) ===")
        self.set_buttons(True)


if __name__ == "__main__":
    root = tk.Tk()
    app = SorterApp(root)
    root.mainloop()
