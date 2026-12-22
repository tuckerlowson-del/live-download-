#!/usr/bin/env python3
"""Native Linux desktop interface for Live Download."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import messagebox, ttk


ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("STEAM_DASHBOARD_PORT", "8765"))
BASE_URL = f"http://127.0.0.1:{PORT}"
BG = "#101820"
PANEL = "#192630"
PANEL_ALT = "#1e2e39"
TEXT = "#edf3f7"
MUTED = "#9aaeba"
BLUE = "#32a9ff"
GREEN = "#63d6a0"
AMBER = "#f5ba66"
RED = "#fb7777"


def format_bytes(value: int | float) -> str:
    amount = max(0.0, float(value or 0))
    if amount < 1024:
        return f"{amount:.0f} B"
    units = ("KB", "MB", "GB", "TB")
    amount /= 1024
    index = 0
    while amount >= 1024 and index < len(units) - 1:
        amount /= 1024
        index += 1
    return f"{amount:.1f} {units[index]}"


def format_speed(value: int | float) -> str:
    return f"{format_bytes(value)}/s"


class LiveDownloadApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.owned_server: subprocess.Popen | None = None
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="live-download-ui")
        self.rows: dict[str, dict] = {}
        self.poll_busy = False
        self.last_status: dict = {}
        self._ensure_server()
        self._configure_window()
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(300, self._poll)

    def _ensure_server(self):
        existing = None
        try:
            existing = self._request("GET", "/api/network", timeout=0.8)
        except Exception:
            pass
        if existing is not None:
            if len(str(existing.get("pairCode", ""))) == 4 and str(existing.get("pairCode", "")).isdigit():
                return
            self._stop_legacy_service()
            for _ in range(20):
                try:
                    network = self._request("GET", "/api/network", timeout=0.3)
                    if len(str(network.get("pairCode", ""))) == 4:
                        return
                except Exception:
                    break
                time.sleep(0.1)
        self.owned_server = subprocess.Popen(
            [sys.executable, str(ROOT / "server.py")],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(40):
            if self.owned_server.poll() is not None:
                raise RuntimeError("The Live Download service stopped during startup.")
            try:
                network = self._request("GET", "/api/network", timeout=0.4)
                if len(str(network.get("pairCode", ""))) == 4:
                    return
            except Exception:
                pass
            time.sleep(0.1)
        self.owned_server.terminate()
        raise RuntimeError("Live Download could not start its local service. Check that port 8765 is free.")

    @staticmethod
    def _stop_legacy_service():
        proc_root = Path("/proc")
        try:
            entries = list(proc_root.iterdir())
        except OSError:
            return
        for entry in entries:
            if not entry.name.isdigit() or int(entry.name) == os.getpid():
                continue
            try:
                args = entry.joinpath("cmdline").read_bytes().split(b"\0")
            except OSError:
                continue
            has_server = any(arg.endswith(b"/server.py") or arg == b"server.py" for arg in args)
            if has_server and b"--open" in args:
                try:
                    os.kill(int(entry.name), signal.SIGTERM)
                except OSError:
                    pass

    @staticmethod
    def _request(method: str, path: str, data: dict | None = None, timeout: float = 2.0) -> dict:
        body = None if data is None else json.dumps(data).encode("utf-8")
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
            headers["Origin"] = BASE_URL
        request = urllib.request.Request(BASE_URL + path, data=body, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(2_000_000).decode("utf-8"))

    def _configure_window(self):
        self.root.title("Live Download")
        self.root.geometry("1100x790")
        self.root.minsize(850, 650)
        self.root.configure(bg=BG)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Sans", 10))
        style.configure("Card.TLabel", background=PANEL, foreground=TEXT, font=("Sans", 10))
        style.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Sans", 9))
        style.configure("Metric.TLabel", background=PANEL, foreground=TEXT, font=("Sans", 17, "bold"))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Sans", 19, "bold"))
        style.configure("TEntry", fieldbackground="#101a22", foreground=TEXT, insertcolor=TEXT, padding=8)
        style.configure("TButton", font=("Sans", 10, "bold"), padding=(12, 8), background=PANEL_ALT, foreground=TEXT)
        style.map("TButton", background=[("active", "#304654"), ("disabled", "#1a242c")])
        style.configure("Primary.TButton", background=BLUE, foreground="#07121a")
        style.map("Primary.TButton", background=[("active", "#75c7ff")], foreground=[("active", "#07121a")])
        style.configure("Horizontal.TProgressbar", troughcolor="#263742", background=BLUE, bordercolor="#263742", lightcolor=BLUE, darkcolor=BLUE)

    def _build_ui(self):
        outer = ttk.Frame(self.root, padding=(24, 20, 24, 18))
        outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 17))
        logo = tk.Label(header, text="L", bg=BLUE, fg="#07121a", font=("Sans", 15, "bold"), width=3, height=1)
        logo.pack(side="left", padx=(0, 11))
        title = ttk.Frame(header)
        title.pack(side="left", fill="y")
        ttk.Label(title, text="LIVE DOWNLOAD", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title, text="LINUX DESKTOP", foreground=MUTED).pack(anchor="w", pady=(1, 0))
        self.connection_label = tk.Label(header, text="CONNECTING", bg="#28343c", fg=AMBER, padx=11, pady=7, font=("Sans", 9, "bold"))
        self.connection_label.pack(side="right", padx=(10, 0))
        self._button(header, "Pair phone", self.show_pairing, side="right")
        self._button(header, "Refresh", self.refresh, side="right")

        self.metrics = {}
        metrics = ttk.Frame(outer)
        metrics.pack(fill="x", pady=(0, 16))
        metric_defs = [
            ("CURRENT SPEED", "current"), ("PEAK SPEED", "peak"),
            ("DRIVE USED", "used"), ("DISK WRITE SPEED", "write"),
        ]
        for index, (caption, key) in enumerate(metric_defs):
            card = ttk.Frame(metrics, style="Card.TFrame", padding=(15, 12))
            card.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 7, 0 if index == 3 else 7))
            metrics.columnconfigure(index, weight=1)
            ttk.Label(card, text=caption, style="Muted.TLabel").pack(anchor="w")
            value = ttk.Label(card, text="—", style="Metric.TLabel")
            value.pack(anchor="w", pady=(7, 2))
            hint = ttk.Label(card, text="Waiting for download activity", style="Muted.TLabel")
            hint.pack(anchor="w")
            self.metrics[key] = (value, hint)

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=(0, 14))
        direct = ttk.Frame(actions, style="Card.TFrame", padding=15)
        direct.pack(side="left", fill="both", expand=True, padx=(0, 7))
        ttk.Label(direct, text="New download", style="Card.TLabel", font=("Sans", 13, "bold")).pack(anchor="w")
        ttk.Label(direct, text="Download a direct HTTP or HTTPS file to Downloads.", style="Muted.TLabel").pack(anchor="w", pady=(3, 10))
        direct_row = ttk.Frame(direct, style="Card.TFrame")
        direct_row.pack(fill="x")
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(direct_row, textvariable=self.url_var)
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.url_entry.bind("<Return>", lambda _event: self.start_download())
        self._button(direct_row, "Start", self.start_download, style="Primary.TButton")

        games = ttk.Frame(actions, style="Card.TFrame", padding=15)
        games.pack(side="left", fill="both", expand=True, padx=(7, 0))
        ttk.Label(games, text="Find a Steam game", style="Card.TLabel", font=("Sans", 13, "bold")).pack(anchor="w")
        ttk.Label(games, text="Search the Store and send the install request to this PC.", style="Muted.TLabel").pack(anchor="w", pady=(3, 10))
        search_row = ttk.Frame(games, style="Card.TFrame")
        search_row.pack(fill="x")
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_var)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.search_entry.bind("<Return>", lambda _event: self.search_games())
        self._button(search_row, "Search", self.search_games, style="Primary.TButton")
        self.search_results = ttk.Frame(games, style="Card.TFrame")
        self.search_results.pack(fill="x", pady=(9, 0))

        list_header = ttk.Frame(outer)
        list_header.pack(fill="x", pady=(1, 8))
        ttk.Label(list_header, text="Downloads", font=("Sans", 15, "bold")).pack(side="left")
        self.updated_label = ttk.Label(list_header, text="Waiting for Steam")
        self.updated_label.pack(side="left", padx=(10, 0))
        self._button(list_header, "Resume all", lambda: self.control("resume-all", ""), side="right")
        self._button(list_header, "Pause all", lambda: self.control("pause", ""), side="right")

        list_holder = ttk.Frame(outer)
        list_holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(list_holder, bg=BG, bd=0, highlightthickness=0)
        scroll = ttk.Scrollbar(list_holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.download_list = ttk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.download_list, anchor="nw")
        self.download_list.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.canvas_window, width=event.width))
        self.empty_label = tk.Label(self.download_list, text="All quiet for now\nStart a file download above or install a game from Steam.", bg=BG, fg=MUTED, font=("Sans", 11), justify="center", pady=45)
        self.empty_label.pack(fill="x")
        self.status_label = ttk.Label(outer, text="Live activity updates automatically.")
        self.status_label.pack(fill="x", pady=(9, 0))

    def _button(self, parent, text: str, command, side: str = "left", style: str = "TButton"):
        button = ttk.Button(parent, text=text, command=command, style=style)
        button.pack(side=side, padx=(8 if side == "right" else 0, 0 if side == "right" else 8))
        return button

    def _submit(self, function, on_success=None, on_error=None):
        future = self.executor.submit(function)

        def done(completed):
            try:
                result = completed.result()
            except Exception as error:
                if on_error:
                    self.root.after(0, lambda error=error: on_error(error))
                return
            if on_success:
                self.root.after(0, lambda result=result: on_success(result))

        future.add_done_callback(done)

    def _poll(self):
        if not self.poll_busy:
            self.poll_busy = True

            def fetch():
                return self._request("GET", "/api/status", timeout=6)

            def success(snapshot):
                self.poll_busy = False
                self.last_status = snapshot
                self.render_status(snapshot)

            def failed(error):
                self.poll_busy = False
                self.connection_label.configure(text="SERVICE ERROR", bg="#452628", fg=RED)
                self.status_label.configure(text=f"Could not read downloads: {error}")

            self._submit(fetch, success, failed)
        self.root.after(1500, self._poll)

    def refresh(self):
        if not self.poll_busy:
            self._poll()

    def render_status(self, snapshot: dict):
        connected = bool(snapshot.get("connected"))
        if connected:
            self.connection_label.configure(text="STEAM CONNECTED", bg="#203d34", fg=GREEN)
        else:
            self.connection_label.configure(text="STEAM MONITORING", bg="#3e3426", fg=AMBER)
        metrics = snapshot.get("metrics", {})
        disk = metrics.get("disk", {})
        self.metrics["current"][0].configure(text=format_speed(metrics.get("currentSpeed", 0)))
        self.metrics["current"][1].configure(text="Live transfer rate")
        self.metrics["peak"][0].configure(text=format_speed(metrics.get("peakSpeed", 0)))
        self.metrics["peak"][1].configure(text="Highest observed")
        self.metrics["used"][0].configure(text=format_bytes(disk.get("used", 0)))
        self.metrics["used"][1].configure(text=f"{disk.get('percent', 0):.1f}% used · {format_bytes(disk.get('free', 0))} free")
        self.metrics["write"][0].configure(text=format_speed(disk.get("writeSpeed", 0)))
        self.metrics["write"][1].configure(text="Live disk writes")
        items = snapshot.get("items", [])
        self.updated_label.configure(text=f"{len(items)} active item{'s' if len(items) != 1 else ''}")
        self.status_label.configure(text=snapshot.get("connectionMessage") or "Live activity updates automatically.")
        self.render_items(items)

    def render_items(self, items: list[dict]):
        current_ids = set()
        for item in items:
            identifier = str(item.get("id", ""))
            current_ids.add(identifier)
            row = self.rows.get(identifier)
            if row is None:
                row = self._create_download_row(identifier)
                self.rows[identifier] = row
            name = str(item.get("name") or "Download")
            phase = str(item.get("phase") or "Downloading")
            total = max(0, int(item.get("total", 0) or 0))
            done = max(0, int(item.get("downloaded", 0) or 0))
            percent = max(0.0, min(100.0, float(item.get("percent", 0) or 0)))
            row["title"].configure(text=name)
            row["state"].configure(text=phase, fg=GREEN if phase == "Complete" else (AMBER if phase == "Paused" else MUTED))
            if total:
                row["bar"].stop()
                row["bar"].configure(mode="determinate", value=percent)
                row["progress"].configure(text=f"{percent:.1f}% · {format_bytes(done)} of {format_bytes(total)}")
            elif phase == "Downloading":
                row["bar"].configure(mode="indeterminate")
                if row["bar_mode"] != "indeterminate":
                    row["bar"].start(12)
                row["progress"].configure(text=f"{format_bytes(done)} downloaded · total size not reported")
            else:
                row["bar"].stop()
                row["bar"].configure(mode="determinate", value=percent)
                row["progress"].configure(text=f"{percent:.1f}%")
            row["bar_mode"] = "indeterminate" if not total and phase == "Downloading" else "determinate"
            row["speed"].configure(text=format_speed(item.get("speed", 0)))
            action_buttons = row["buttons"]
            if item.get("controllable", True) and phase not in ("Complete", "Installing"):
                if phase == "Paused":
                    action_buttons["pause"].pack_forget()
                    action_buttons["retry"].pack_forget()
                    action_buttons["resume"].pack(side="right", padx=(5, 0))
                elif phase == "Failed":
                    action_buttons["pause"].pack_forget()
                    action_buttons["resume"].pack_forget()
                    action_buttons["retry"].pack(side="right", padx=(5, 0))
                else:
                    action_buttons["resume"].pack_forget()
                    action_buttons["retry"].pack_forget()
                    action_buttons["pause"].pack(side="right", padx=(5, 0))
            else:
                for button in action_buttons.values():
                    button.pack_forget()
            error = item.get("error", "")
            row["error"].configure(text=str(error), fg=RED)
        for identifier in set(self.rows) - current_ids:
            self.rows.pop(identifier)["frame"].destroy()
        if items:
            self.empty_label.pack_forget()
        else:
            self.empty_label.pack(fill="x")

    def _create_download_row(self, identifier: str) -> dict:
        frame = ttk.Frame(self.download_list, style="Card.TFrame", padding=(14, 11))
        frame.pack(fill="x", pady=(0, 7))
        head = ttk.Frame(frame, style="Card.TFrame")
        head.pack(fill="x")
        title = ttk.Label(head, text="Download", style="Card.TLabel", font=("Sans", 11, "bold"))
        title.pack(side="left", fill="x", expand=True)
        state = tk.Label(head, text="Downloading", bg=PANEL, fg=MUTED, font=("Sans", 9, "bold"))
        state.pack(side="left", padx=9)
        action_frame = ttk.Frame(head, style="Card.TFrame")
        action_frame.pack(side="right")
        buttons = {
            "pause": ttk.Button(action_frame, text="Pause", command=lambda: self.control("pause", identifier)),
            "resume": ttk.Button(action_frame, text="Resume", command=lambda: self.control("resume", identifier)),
            "retry": ttk.Button(action_frame, text="Retry", command=lambda: self.control("retry", identifier)),
        }
        bar = ttk.Progressbar(frame, maximum=100, mode="determinate")
        bar.pack(fill="x", pady=(9, 4))
        footer = ttk.Frame(frame, style="Card.TFrame")
        footer.pack(fill="x")
        progress = ttk.Label(footer, text="", style="Muted.TLabel")
        progress.pack(side="left")
        speed = ttk.Label(footer, text="", style="Muted.TLabel")
        speed.pack(side="right")
        error = tk.Label(frame, text="", bg=PANEL, fg=RED, anchor="w", font=("Sans", 9))
        error.pack(fill="x", pady=(3, 0))
        return {"frame": frame, "title": title, "state": state, "bar": bar, "bar_mode": "determinate", "progress": progress, "speed": speed, "error": error, "buttons": buttons}

    def start_download(self):
        url = self.url_var.get().strip()
        if not url:
            return
        self.url_entry.configure(state="disabled")

        def start():
            return self._request("POST", "/api/download", {"url": url}, timeout=5)

        def done(_result):
            self.url_var.set("")
            self.url_entry.configure(state="normal")
            self.status_label.configure(text="Download started in ~/Downloads.")

        def failed(error):
            self.url_entry.configure(state="normal")
            messagebox.showerror("Could not start download", str(error), parent=self.root)

        self._submit(start, done, failed)

    def search_games(self):
        query = self.search_var.get().strip()
        if not query:
            return
        self.search_results.configure(height=1)
        for widget in self.search_results.winfo_children():
            widget.destroy()
        ttk.Label(self.search_results, text="Searching Steam Store…", style="Muted.TLabel").pack(anchor="w")
        path = "/api/search?" + urllib.parse.urlencode({"q": query})

        def search():
            return self._request("GET", path, timeout=12).get("items", [])

        self._submit(search, self._show_game_results, lambda error: messagebox.showerror("Steam search failed", str(error), parent=self.root))

    def _show_game_results(self, results: list[dict]):
        for widget in self.search_results.winfo_children():
            widget.destroy()
        if not results:
            ttk.Label(self.search_results, text="No games found.", style="Muted.TLabel").pack(anchor="w")
            return
        for game in results[:5]:
            row = ttk.Frame(self.search_results, style="Card.TFrame")
            row.pack(fill="x", pady=2)
            title = ttk.Label(row, text=f"{game.get('name', 'Steam game')}  {game.get('price', '')}", style="Card.TLabel")
            title.pack(side="left", fill="x", expand=True)
            appid = str(game.get("id", ""))
            ttk.Button(row, text="Install", command=lambda value=appid: self.control("install", value), style="Primary.TButton").pack(side="right")

    def control(self, action: str, identifier: str):
        def send():
            return self._request("POST", "/api/control", {"action": action, "appid": identifier}, timeout=5)

        def failed(error):
            messagebox.showerror("Download control failed", str(error), parent=self.root)

        self._submit(send, lambda _result: None, failed)

    def show_pairing(self):
        try:
            network = self._request("GET", "/api/network", timeout=2)
        except Exception as error:
            messagebox.showerror("Pairing unavailable", str(error), parent=self.root)
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Pair Android phone")
        dialog.configure(bg=BG)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        panel = tk.Frame(dialog, bg=PANEL, padx=23, pady=21)
        panel.pack(fill="both", expand=True, padx=16, pady=16)
        tk.Label(panel, text="CONNECT YOUR PHONE", bg=PANEL, fg=BLUE, font=("Sans", 9, "bold")).pack(anchor="w")
        tk.Label(panel, text="Use the same Wi-Fi network", bg=PANEL, fg=TEXT, font=("Sans", 16, "bold")).pack(anchor="w", pady=(8, 4))
        tk.Label(panel, text="In the Live Download Android app, enter one address and this 4-digit code.", bg=PANEL, fg=MUTED, font=("Sans", 10), wraplength=440, justify="left").pack(anchor="w", pady=(0, 14))
        addresses = network.get("addresses", [])
        port = int(network.get("port", PORT))
        if addresses:
            for address in addresses:
                text = f"http://{address}:{port}"
                row = tk.Frame(panel, bg=PANEL_ALT, padx=10, pady=9)
                row.pack(fill="x", pady=3)
                tk.Label(row, text=text, bg=PANEL_ALT, fg=TEXT, font=("Sans", 10, "bold")).pack(side="left", fill="x", expand=True)
                tk.Button(row, text="Copy", command=lambda value=text: self.copy_text(value), bg="#31506a", fg=TEXT, relief="flat", padx=10).pack(side="right")
        else:
            tk.Label(panel, text="No Wi-Fi address detected. Connect this PC to the same network as your phone.", bg=PANEL, fg=AMBER, font=("Sans", 10), wraplength=440, justify="left").pack(anchor="w")
        code = str(network.get("pairCode", "----"))
        code_row = tk.Frame(panel, bg=PANEL, pady=13)
        code_row.pack(fill="x")
        tk.Label(code_row, text="4-DIGIT ACCESS CODE", bg=PANEL, fg=MUTED, font=("Sans", 9, "bold")).pack(side="left")
        tk.Label(code_row, text=code, bg=PANEL, fg=BLUE, font=("Sans", 25, "bold")).pack(side="right")
        tk.Label(panel, text="The code changes whenever Live Download restarts. After pairing, your phone saves its connection.", bg=PANEL, fg=MUTED, font=("Sans", 9), wraplength=440, justify="left").pack(anchor="w", pady=(0, 10))
        ttk.Button(panel, text="Done", command=dialog.destroy).pack(anchor="e", pady=(7, 0))
        dialog.update_idletasks()
        dialog.geometry(f"{dialog.winfo_reqwidth()}x{dialog.winfo_reqheight()}")

    def copy_text(self, value: str):
        self.root.clipboard_clear()
        self.root.clipboard_append(value)
        self.status_label.configure(text="Network address copied.")

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.owned_server and self.owned_server.poll() is None:
            self.owned_server.terminate()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        LiveDownloadApp(root)
    except Exception as error:
        root.destroy()
        message = f"Live Download could not start: {error}"
        print(message, file=sys.stderr)
        try:
            fallback = tk.Tk()
            fallback.withdraw()
            messagebox.showerror("Live Download", message)
            fallback.destroy()
        except Exception:
            pass
        raise SystemExit(1)
    root.mainloop()


if __name__ == "__main__":
    main()
