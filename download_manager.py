"""Small resumable HTTP download queue used by Live Download."""

from __future__ import annotations

import email.message
import mimetypes
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


DOWNLOAD_DIR = Path.home() / "Downloads"
CHUNK_SIZE = 128 * 1024


@dataclass
class DownloadTask:
    identifier: str
    url: str
    name: str
    state: str = "Queued"
    downloaded: int = 0
    total: int = 0
    speed: int = 0
    error: str = ""
    paused: bool = False
    part_path: Path | None = None
    final_path: Path | None = None
    worker: threading.Thread | None = None
    condition: threading.Condition = field(default_factory=threading.Condition, repr=False)


class DownloadManager:
    def __init__(self, destination: Path = DOWNLOAD_DIR):
        self.destination = destination
        self.lock = threading.RLock()
        self.tasks: dict[str, DownloadTask] = {}

    def start(self, url: str) -> dict:
        url = url.strip()
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Enter a direct HTTP or HTTPS download link")
        self.destination.mkdir(parents=True, exist_ok=True)
        task_id = secrets.token_hex(8)
        task = DownloadTask(task_id, url, self._url_name(url))
        task.part_path = self.destination / f".{task_id}.live-download.part"
        with self.lock:
            self.tasks[task_id] = task
            self._launch(task)
        return {"id": f"download:{task_id}", "name": task.name}

    @staticmethod
    def _url_name(url: str) -> str:
        name = Path(unquote(urlsplit(url).path)).name
        name = re.sub(r"[\x00-\x1f\x7f/\\]+", "_", name).strip(" .")
        return name[:180] or "download"

    def _unique_path(self, name: str) -> Path:
        candidate = self.destination / name
        if not candidate.exists():
            return candidate
        stem, suffix = candidate.stem, candidate.suffix
        index = 2
        while True:
            candidate = self.destination / f"{stem} ({index}){suffix}"
            if not candidate.exists():
                return candidate
            index += 1

    @staticmethod
    def _response_name(response, fallback: str) -> str:
        disposition = response.headers.get("Content-Disposition", "")
        if disposition:
            message = email.message.Message()
            message["content-disposition"] = disposition
            value = message.get_param("filename", header="content-disposition")
            if isinstance(value, str) and value:
                safe = re.sub(r"[\x00-\x1f\x7f/\\]+", "_", value).strip(" .")
                if safe:
                    return safe[:180]
        mime = response.headers.get_content_type()
        if fallback == "download" and mime in ("application/zip", "application/octet-stream"):
            return "download.zip" if mime == "application/zip" else fallback
        guessed = mimetypes.guess_extension(mime or "")
        return fallback if Path(fallback).suffix or not guessed else fallback + guessed

    @staticmethod
    def _content_total(response, offset: int) -> int:
        content_range = response.headers.get("Content-Range", "")
        match = re.search(r"/(\d+)\s*$", content_range)
        if match:
            return int(match.group(1))
        length = response.headers.get("Content-Length")
        try:
            return offset + max(0, int(length)) if length is not None else 0
        except ValueError:
            return 0

    def _launch(self, task: DownloadTask) -> None:
        task.worker = threading.Thread(target=self._run, args=(task,), daemon=True, name=f"live-download-{task.identifier}")
        task.worker.start()

    def _run(self, task: DownloadTask) -> None:
        assert task.part_path is not None
        try:
            while True:
                with task.condition:
                    while task.paused:
                        task.state = "Paused"
                        task.speed = 0
                        task.condition.wait(timeout=1)
                    task.state = "Downloading"

                offset = task.part_path.stat().st_size if task.part_path.exists() else 0
                headers = {"User-Agent": "LiveDownload/1.0"}
                if offset:
                    headers["Range"] = f"bytes={offset}-"
                request = Request(task.url, headers=headers)
                try:
                    response = urlopen(request, timeout=15)
                except HTTPError as error:
                    if error.code == 416 and task.total and offset >= task.total:
                        self._finish(task)
                        return
                    raise

                with response:
                    status = getattr(response, "status", response.getcode())
                    if offset and status != 206:
                        response.close()
                        task.part_path.unlink(missing_ok=True)
                        task.downloaded = 0
                        task.total = 0
                        continue

                    if task.final_path is None:
                        task.name = self._response_name(response, task.name)
                        task.final_path = self._unique_path(task.name)
                    task.total = self._content_total(response, offset)
                    mode = "ab" if offset else "wb"
                    last_time = time.monotonic()
                    last_count = offset
                    paused = False
                    with task.part_path.open(mode) as output:
                        while True:
                            chunk = response.read(CHUNK_SIZE)
                            if not chunk:
                                break
                            with task.condition:
                                if task.paused:
                                    task.state = "Paused"
                                    task.speed = 0
                                    paused = True
                                else:
                                    output.write(chunk)
                                    task.downloaded += len(chunk)
                                    now = time.monotonic()
                                    elapsed = now - last_time
                                    if elapsed >= 0.35:
                                        task.speed = int((task.downloaded - last_count) / elapsed)
                                        last_time, last_count = now, task.downloaded
                            if paused:
                                break
                    if paused:
                        continue
                    self._finish(task)
                    return
        except Exception as error:
            with task.condition:
                task.state = "Failed"
                task.error = str(error)[:300]
                task.speed = 0

    @staticmethod
    def _finish(task: DownloadTask) -> None:
        if task.part_path and task.final_path:
            os.replace(task.part_path, task.final_path)
        with task.condition:
            task.state = "Complete"
            task.speed = 0
            task.paused = False
            task.error = ""

    def control(self, action: str, identifier: str) -> None:
        task_id = identifier.removeprefix("download:")
        with self.lock:
            task = self.tasks.get(task_id)
        if task is None:
            raise ValueError("Download was not found")
        with task.condition:
            if action == "pause" and task.state == "Downloading":
                task.paused = True
                task.state = "Paused"
                task.speed = 0
            elif action in ("resume", "retry") and task.state in ("Paused", "Failed", "Queued"):
                was_alive = bool(task.worker and task.worker.is_alive())
                task.paused = False
                task.error = ""
                task.state = "Queued"
                task.condition.notify_all()
                if not was_alive:
                    self._launch(task)
            else:
                raise ValueError(f"Cannot {action} a {task.state.lower()} download")

    def control_all(self, action: str) -> int:
        with self.lock:
            identifiers = [task.identifier for task in self.tasks.values()]
        changed = 0
        for task_id in identifiers:
            try:
                self.control(action, f"download:{task_id}")
                changed += 1
            except ValueError:
                pass
        return changed

    def items(self) -> list[dict]:
        with self.lock:
            tasks = list(self.tasks.values())
        result = []
        for task in tasks:
            with task.condition:
                percent = round(min(100, task.downloaded * 100 / task.total), 1) if task.total else (100 if task.state == "Complete" else 0)
                result.append({
                    "id": f"download:{task.identifier}",
                    "name": task.name,
                    "phase": task.state,
                    "percent": percent,
                    "downloaded": task.downloaded,
                    "total": task.total,
                    "speed": task.speed,
                    "source": "http-download",
                    "paused": task.state == "Paused",
                    "controllable": task.state != "Complete",
                    "error": task.error,
                })
        return result


DOWNLOADS = DownloadManager()
