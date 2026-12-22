#!/usr/bin/env python3
"""Local Steam download dashboard. Uses only Python's standard library."""

from __future__ import annotations

import base64
import glob
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlsplit
from urllib.request import Request, urlopen

from download_manager import DOWNLOADS


ROOT = Path(__file__).resolve().parent
HOME = Path.home()
STEAM_ROOT = Path(os.environ.get("STEAM_ROOT", HOME / ".local/share/Steam"))
STEAM_LOGS = STEAM_ROOT / "logs"
HOST = "127.0.0.1"
PORT = int(os.environ.get("STEAM_DASHBOARD_PORT", "8765"))
CDP_PORT = int(os.environ.get("STEAM_CDP_PORT", "8080"))
CLIENT_ID = 0
CONFIG_DIR = HOME / ".config/live-download"
TOKEN_PATH = CONFIG_DIR / "lan-access-token"
METRICS_PATH = CONFIG_DIR / "metrics.json"


def network_addresses() -> list[str]:
    try:
        result = subprocess.run(
            ["ip", "-o", "-4", "addr", "show", "scope", "global"],
            capture_output=True, text=True, timeout=2,
        )
        addresses = re.findall(r"\binet\s+(\d+\.\d+\.\d+\.\d+)/", result.stdout)
        return sorted({address for address in addresses if ipaddress.ip_address(address).is_private})
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def load_access_token() -> str:
    CONFIG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        token = TOKEN_PATH.read_text().strip()
        if token:
            os.chmod(TOKEN_PATH, 0o600)
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(32)
    TOKEN_PATH.write_text(token)
    os.chmod(TOKEN_PATH, 0o600)
    return token


ACCESS_TOKEN = load_access_token()
PAIR_CODE = f"{secrets.randbelow(10_000):04d}"
LAN_ADDRESSES = network_addresses()
ALLOWED_HOSTS = {"127.0.0.1", "localhost", *LAN_ADDRESSES}
BIND_HOST = "0.0.0.0" if LAN_ADDRESSES else HOST
PAIR_FAILURES: dict[str, tuple[int, float]] = {}
PAIR_FAILURES_LOCK = threading.Lock()


def verify_pair_code(client_ip: str, supplied: str) -> tuple[bool, int]:
    """Check the short LAN pairing code and throttle guesses by device."""
    now = time.monotonic()
    with PAIR_FAILURES_LOCK:
        attempts, blocked_until = PAIR_FAILURES.get(client_ip, (0, 0.0))
        if blocked_until > now:
            return False, max(1, int(blocked_until - now))
        if hmac.compare_digest(supplied, PAIR_CODE):
            PAIR_FAILURES.pop(client_ip, None)
            return True, 0
        attempts += 1
        if attempts >= 5:
            blocked_until = now + 300
            PAIR_FAILURES[client_ip] = (0, blocked_until)
            return False, 300
        PAIR_FAILURES[client_ip] = (attempts, 0.0)
        return False, 0


def cdp_targets() -> list[dict]:
    url = f"http://127.0.0.1:{CDP_PORT}/json/list"
    with urllib.request.urlopen(url, timeout=1.5) as response:
        return json.loads(response.read().decode("utf-8"))


class CDP:
    """Small synchronous WebSocket client for Steam's loopback CEF endpoint."""

    def __init__(self, ws_url: str):
        parsed = urlparse(ws_url)
        if parsed.scheme != "ws" or parsed.hostname not in ("127.0.0.1", "localhost"):
            raise RuntimeError("Steam's debug endpoint must be on localhost")
        self.sock = socket.create_connection((parsed.hostname, parsed.port or 80), timeout=2)
        self.sock.settimeout(3)
        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        path = parsed.path + (("?" + parsed.query) if parsed.query else "")
        request = (
            f"GET {path} HTTP/1.1\r\nHost: {parsed.hostname}:{parsed.port}\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode("ascii"))
        header = b""
        while b"\r\n\r\n" not in header and len(header) < 16384:
            part = self.sock.recv(1)
            if not part:
                raise RuntimeError("Steam closed the debug connection")
            header += part
        if b" 101 " not in header.split(b"\r\n", 1)[0]:
            raise RuntimeError("Steam rejected the debug connection")
        self.next_id = 0

    def _read_exact(self, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            part = self.sock.recv(size - len(data))
            if not part:
                raise RuntimeError("Steam closed the debug connection")
            data.extend(part)
        return bytes(data)

    def _recv_text(self) -> str:
        chunks: list[bytes] = []
        while True:
            head = self._read_exact(2)
            opcode, length = head[0] & 0x0F, head[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if head[1] & 0x80 else None
            payload = self._read_exact(length)
            if mask:
                payload = bytes(value ^ mask[i % 4] for i, value in enumerate(payload))
            if opcode == 8:
                raise RuntimeError("Steam closed the debug connection")
            if opcode in (1, 2):
                chunks = [payload]
            elif opcode == 0:
                chunks.append(payload)
            if head[0] & 0x80:
                return b"".join(chunks).decode("utf-8", "replace")

    def _send(self, body: bytes) -> None:
        mask = secrets.token_bytes(4)
        length = len(body)
        if length < 126:
            header = bytes((0x81, 0x80 | length))
        elif length < 65536:
            header = bytes((0x81, 0x80 | 126)) + struct.pack("!H", length)
        else:
            header = bytes((0x81, 0x80 | 127)) + struct.pack("!Q", length)
        self.sock.sendall(header + mask + bytes(value ^ mask[i % 4] for i, value in enumerate(body)))

    def evaluate(self, expression: str):
        self.next_id += 1
        call_id = self.next_id
        payload = json.dumps({
            "id": call_id,
            "method": "Runtime.evaluate",
            "params": {
                "expression": expression,
                "awaitPromise": True,
                "returnByValue": True,
                "userGesture": True,
            },
        }).encode("utf-8")
        self._send(payload)
        while True:
            message = json.loads(self._recv_text())
            if message.get("id") != call_id:
                continue
            if "error" in message:
                raise RuntimeError(message["error"].get("message", "Steam JavaScript call failed"))
            result = message.get("result", {}).get("result", {})
            if result.get("exceptionDetails"):
                raise RuntimeError(result["exceptionDetails"].get("text", "Steam JavaScript error"))
            return result.get("value")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def with_steam_page(fn):
    targets = cdp_targets()
    pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    if not pages:
        raise RuntimeError("Steam's UI page is not ready yet")
    # SharedJSContext exposes the same client APIs as the actual desktop UI.
    pages.sort(key=lambda t: ("sharedjscontext" not in (t.get("title", "").lower()), "steam" not in (t.get("title", "").lower())))
    last_error = None
    for target in pages:
        client = None
        try:
            client = CDP(target["webSocketDebuggerUrl"])
            available = client.evaluate("typeof SteamClient !== 'undefined'")
            if available:
                return fn(client)
        except Exception as exc:
            last_error = exc
        finally:
            if client:
                client.close()
    if last_error:
        raise RuntimeError(str(last_error))
    raise RuntimeError("Steam's download controls are not available in its current UI")


def read_steam_js() -> dict:
    expression = r"""(() => {
      const d = window.downloadsStore;
      const overview = d && d.LocalDownloadOverview;
      const all = d && d.AllTransfers;
      const rows = !all ? [] : Array.isArray(all) ? all :
        (typeof all.values === 'function' ? Array.from(all.values()) : Object.values(all));
      const transfers = rows.map(x => ({
        appid: Number(x.appid || x.app_id || 0), active: !!x.active,
        queueIndex: Number(x.queue_index ?? -1), completed: !!x.completed,
        deferredTime: Number(x.deferred_time || 0)
      })).filter(x => x.appid && !x.completed);
      const appid = Number(overview && overview.update_appid || 0);
      const app = appid && window.appStore && window.appStore.GetAppOverviewByAppID(appid);
      return JSON.stringify({
        ready: !!d,
        overview: overview ? {
          appid,
          name: (app && (app.display_name || app.strDisplayName)) || '',
          state: String(overview.update_state || ''),
          percent: Number(overview.overall_percent_complete || 0),
          bytesPerSecond: Number(overview.update_network_bytes_per_second || 0),
          paused: !!overview.paused,
          etaSeconds: Number(overview.update_estimate_seconds_remaining || 0)
        } : null,
        transfers
      });
    })()"""
    raw = with_steam_page(lambda client: client.evaluate(expression))
    if isinstance(raw, str):
        return json.loads(raw)
    return raw if isinstance(raw, dict) else {}


def open_steam_install(appid: int) -> None:
    if appid < 1 or appid > 2_147_483_647:
        raise ValueError("Invalid Steam app ID")
    subprocess.Popen(
        ["xdg-open", f"steam://install/{appid}"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def steam_search(query: str) -> list[dict]:
    query = query.strip()[:100]
    if not query:
        return []
    url = "https://store.steampowered.com/api/storesearch/?" + urlencode({"term": query, "l": "en", "cc": "za"})
    request = Request(url, headers={"User-Agent": "LiveDownload/1.0"})
    with urlopen(request, timeout=8) as response:
        payload = json.loads(response.read(1_000_000).decode("utf-8"))
    return [{
        "id": int(item.get("id", 0)),
        "name": str(item.get("name", ""))[:160],
        "image": str(item.get("tiny_image", "")),
        "price": str((item.get("price") or {}).get("final_formatted", "")),
    } for item in payload.get("items", []) if item.get("id") and item.get("name")][:12]


def control_steam(action: str, appid: int | None) -> None:
    if action == "pause":
        expression = 'SteamClient.Downloads.EnableAllDownloads(false, "0"); "paused"'
    elif action == "resume-all":
        expression = 'SteamClient.Downloads.EnableAllDownloads(true, "0"); "resumed"'
    elif action == "resume" and appid:
        expression = f'SteamClient.Downloads.ResumeAppUpdate({int(appid)}, "0"); "resumed"'
    elif action == "install" and appid:
        open_steam_install(int(appid))
        return
    elif action == "retry" and appid:
        open_steam_install(int(appid))
        return
    else:
        raise ValueError("Unsupported Steam download action")
    with_steam_page(lambda client: client.evaluate(expression))


def steam_libraries() -> list[Path]:
    libraries = [STEAM_ROOT]
    vdf = STEAM_ROOT / "steamapps/libraryfolders.vdf"
    if vdf.exists():
        try:
            text = vdf.read_text(errors="replace")
            for value in re.findall(r'"path"\s*"((?:\\.|[^"\\])*)"', text):
                path = Path(value.replace('\\\\', '\\').replace('\\"', '"')).expanduser()
                if path not in libraries:
                    libraries.append(path)
        except OSError:
            pass
    return libraries


def keyvalue(text: str, key: str) -> str:
    match = re.search(r'"' + re.escape(key) + r'"\s*"((?:\\.|[^"\\])*)"', text)
    return match.group(1).replace('\\"', '"') if match else ""


def read_manifest_downloads() -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for library in steam_libraries():
        for filename in glob.glob(str(library / "steamapps/appmanifest_*.acf")):
            appid = Path(filename).stem.removeprefix("appmanifest_")
            if appid in seen:
                continue
            seen.add(appid)
            try:
                text = Path(filename).read_text(errors="replace")
            except OSError:
                continue
            try:
                flags = int(keyvalue(text, "StateFlags") or "0")
                downloaded = int(keyvalue(text, "BytesDownloaded") or "0")
                to_download = int(keyvalue(text, "BytesToDownload") or "0")
                staged = int(keyvalue(text, "BytesStaged") or "0")
                to_stage = int(keyvalue(text, "BytesToStage") or "0")
            except ValueError:
                continue
            # StateFlags=4 means fully installed. Keep active download or staging jobs.
            if flags == 4 or not (to_download or to_stage):
                continue
            phase = "Downloading" if to_download and downloaded < to_download else "Installing"
            total = to_download if phase == "Downloading" else to_stage
            done = downloaded if phase == "Downloading" else staged
            items.append({
                "id": appid,
                "name": keyvalue(text, "name") or f"Steam app {appid}",
                "phase": phase,
                "percent": round(min(100, done * 100 / total), 1) if total else 0,
                "downloaded": done,
                "total": total,
                "source": "manifest",
            })
    return items


def client_update() -> dict | None:
    path = STEAM_LOGS / "bootstrap_log.txt"
    try:
        lines = path.read_text(errors="replace")[-300_000:].splitlines()
    except OSError:
        return None
    update = None
    pattern = re.compile(r"Downloading update \(([\d,]+) of ([\d,]+) KB\)")
    for line in reversed(lines):
        match = pattern.search(line)
        if match:
            done = int(match.group(1).replace(",", "")) * 1024
            total = int(match.group(2).replace(",", "")) * 1024
            update = {
                "id": "steam-client-update",
                "name": "Steam client update",
                "phase": "Updating Steam",
                "percent": round(min(100, done * 100 / total), 1) if total else 0,
                "downloaded": done,
                "total": total,
                "source": "bootstrap-log",
                "controllable": False,
            }
            break
        if "Update complete" in line or "Update canceled" in line:
            return None
    if not update:
        return None
    try:
        processes = subprocess.run(["pgrep", "-f", r"steam -child-update-ui"], capture_output=True, text=True, timeout=1)
        if not processes.stdout.strip():
            return None
    except (OSError, subprocess.TimeoutExpired):
        pass
    return update


class MetricTracker:
    def __init__(self):
        self.lock = threading.Lock()
        self.last_counts: dict[str, tuple[int, float]] = {}
        try:
            self.saved = json.loads(METRICS_PATH.read_text())
        except (OSError, ValueError, TypeError):
            self.saved = {}
        self.peak_speed = max(0, int(self.saved.get("peak_speed", 0) or 0))
        self.peak_disk_used = max(0, int(self.saved.get("peak_disk_used", 0) or 0))
        self.peak_disk_total = max(0, int(self.saved.get("peak_disk_total", 0) or 0))
        self.last_disk_writes: dict[str, tuple[int, float]] = {}

    def _save(self):
        CONFIG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = METRICS_PATH.with_suffix(".tmp")
        temporary.write_text(json.dumps({
            "peak_speed": self.peak_speed,
            "peak_disk_used": self.peak_disk_used,
            "peak_disk_total": self.peak_disk_total,
        }))
        os.chmod(temporary, 0o600)
        temporary.replace(METRICS_PATH)

    def sample(self, items: list[dict]) -> dict:
        now = time.monotonic()
        observed_speed = sum(max(0, int(item.get("speed", 0) or 0)) for item in items)
        estimated_speed = 0
        with self.lock:
            for item in items:
                if item.get("phase") not in ("Downloading", "Updating Steam"):
                    continue
                downloaded = item.get("downloaded")
                if downloaded is None:
                    continue
                identifier = str(item.get("id", ""))
                current = max(0, int(downloaded))
                previous = self.last_counts.get(identifier)
                if previous:
                    old_count, old_time = previous
                    elapsed = now - old_time
                    if elapsed >= 1:
                        if current >= old_count:
                            estimated_speed += int((current - old_count) / elapsed)
                        self.last_counts[identifier] = (current, now)
                else:
                    self.last_counts[identifier] = (current, now)
            current_speed = max(observed_speed, estimated_speed)
            old_peak = self.peak_speed
            self.peak_speed = max(self.peak_speed, current_speed)

            disks = []
            disk_write_speed = 0
            changed = self.peak_speed > old_peak
            seen_devices: set[str] = set()
            libraries = steam_libraries()
            if DOWNLOADS.destination.exists():
                libraries.append(DOWNLOADS.destination)
            for library in libraries:
                try:
                    device_number = os.stat(library).st_dev
                    device = str(device_number)
                    if device in seen_devices:
                        continue
                    seen_devices.add(device)
                    usage = shutil.disk_usage(library)
                except OSError:
                    continue
                major, minor = os.major(device_number), os.minor(device_number)
                try:
                    stat_path = Path(f"/sys/dev/block/{major}:{minor}/stat")
                    sectors_written = int(stat_path.read_text().split()[6])
                    previous_io = self.last_disk_writes.get(device)
                    if previous_io:
                        old_sectors, old_time = previous_io
                        elapsed = now - old_time
                        if elapsed >= 0.5 and sectors_written >= old_sectors:
                            disk_write_speed += int((sectors_written - old_sectors) * 512 / elapsed)
                    self.last_disk_writes[device] = (sectors_written, now)
                except (OSError, IndexError, ValueError):
                    pass
                current_used = max(0, usage.total - usage.free)
                disks.append({
                    "path": str(library),
                    "used": current_used,
                    "free": usage.free,
                    "total": usage.total,
                    "percent": round(current_used * 100 / usage.total, 1) if usage.total else 0,
                })
            used = sum(disk["used"] for disk in disks)
            free = sum(disk["free"] for disk in disks)
            total = sum(disk["total"] for disk in disks)
            previous_disk_peak = self.peak_disk_used
            previous_disk_total = self.peak_disk_total
            if total and self.peak_disk_total != total:
                self.peak_disk_used = used
                self.peak_disk_total = total
            elif total:
                self.peak_disk_used = max(self.peak_disk_used, used)
            if self.peak_disk_used != previous_disk_peak or self.peak_disk_total != previous_disk_total:
                changed = True
            if changed:
                self._save()
            return {
                "currentSpeed": current_speed,
                "peakSpeed": self.peak_speed,
                "disk": {
                    "used": used,
                    "free": free,
                    "total": total,
                    "peakUsed": self.peak_disk_used,
                    "percent": round(used * 100 / total, 1) if total else 0,
                    "peakPercent": round(self.peak_disk_used * 100 / total, 1) if total else 0,
                    "volumes": len(disks),
                    "writeSpeed": disk_write_speed,
                },
            }


METRICS = MetricTracker()


def status_snapshot() -> dict:
    items = read_manifest_downloads()
    client = None
    cdp_error = None
    try:
        client = read_steam_js()
    except Exception as exc:
        cdp_error = str(exc)
    if client and client.get("ready"):
        overview = client.get("overview")
        transfers = client.get("transfers", [])
        if overview and overview.get("appid"):
            found = next((item for item in items if item["id"] == str(overview["appid"])), None)
            items = [item for item in items if item["id"] != str(overview["appid"])]
            steam_percent = max(0.0, min(100.0, float(overview.get("percent", 0) or 0)))
            # Some Steam client builds expose this field as a 0..1 fraction.
            if 0 < steam_percent <= 1:
                steam_percent *= 100
            manifest_percent = float((found or {}).get("percent", 0) or 0)
            percent = steam_percent if steam_percent > 0 else manifest_percent
            items.insert(0, {
                **(found or {}),
                "id": str(overview["appid"]),
                "name": overview.get("name") or (found or {}).get("name") or f"Steam app {overview['appid']}",
                "phase": "Paused" if overview.get("paused") else overview.get("state") or "Downloading",
                "percent": round(min(100, max(0, percent)), 1),
                "downloaded": (found or {}).get("downloaded", 0),
                "total": (found or {}).get("total", 0),
                "speed": overview.get("bytesPerSecond", 0),
                "etaSeconds": overview.get("etaSeconds", 0),
                "source": "steam-client",
                "paused": overview.get("paused", False),
                "controllable": True,
            })
        elif transfers:
            known_ids = {item["id"] for item in items}
            for transfer in transfers:
                appid = str(transfer.get("appid", ""))
                if appid and appid not in known_ids:
                    items.append({
                        "id": appid,
                        "name": f"Steam app {appid}",
                        "phase": "Paused" if not transfer.get("active") else "In queue",
                        "percent": 0,
                        "source": "steam-client",
                        "paused": not transfer.get("active"),
                        "controllable": True,
                    })
    items.extend(DOWNLOADS.items())
    update = client_update()
    if update:
        items.insert(0, update)
    metrics = METRICS.sample(items)
    if metrics["currentSpeed"]:
        for item in items:
            if item.get("phase") in ("Downloading", "Updating Steam") and not item.get("speed"):
                item["speed"] = metrics["currentSpeed"]
                break
    return {
        "connected": bool(client and client.get("ready")),
        "controlAvailable": bool(client and client.get("ready")),
        "connectionMessage": None if client and client.get("ready") else (
            "Steam is finishing its first update. Pause and resume controls appear after Steam restarts." if update else
            "Progress is read from Steam's local files. Restart Steam after its update to enable dashboard controls." if cdp_error else
            "Steam's download bridge is not available yet."
        ),
        "items": items,
        "metrics": metrics,
        "checkedAt": time.time(),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "LiveDownload/1.0"

    def log_message(self, fmt, *args):
        print("[live-download] " + fmt % args, flush=True)

    def send_json(self, value: dict, code: int = 200):
        body = json.dumps(value).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _client_is_local(self) -> bool:
        try:
            return ipaddress.ip_address(self.client_address[0]).is_loopback
        except ValueError:
            return False

    def _request_host(self) -> str:
        return (urlsplit("//" + self.headers.get("Host", "")).hostname or "").lower()

    def _authorized(self) -> bool:
        if self._client_is_local():
            return True
        bearer = self.headers.get("Authorization", "")
        supplied = bearer[7:] if bearer.startswith("Bearer ") else ""
        return bool(supplied) and hmac.compare_digest(supplied, ACCESS_TOKEN)

    def do_GET(self):
        path = urlsplit(self.path).path
        host = self._request_host()
        if host not in ALLOWED_HOSTS or self.headers.get("Host", "").rsplit(":", 1)[-1] != str(PORT):
            self.send_json({"error": "This host is not enabled for the local dashboard"}, 403)
            return
        if path == "/api/network":
            if not self._client_is_local() or host not in ("127.0.0.1", "localhost"):
                self.send_json({"error": "Open sharing settings from the Steam computer"}, 403)
                return
            self.send_json({"addresses": LAN_ADDRESSES, "port": PORT, "pairCode": PAIR_CODE})
            return
        if path == "/api/status":
            if not self._authorized():
                self.send_json({"error": "Pair this device with the private Live Download link"}, 401)
                return
            snapshot = status_snapshot()
            snapshot["remote"] = not self._client_is_local()
            self.send_json(snapshot)
            return
        if path == "/api/search":
            if not self._authorized():
                self.send_json({"error": "Pair this device with the private Live Download link"}, 401)
                return
            try:
                query = parse_qs(urlsplit(self.path).query).get("q", [""])[0]
                self.send_json({"items": steam_search(query)})
            except Exception as exc:
                self.send_json({"error": str(exc)[:200]}, 502)
            return
        path = "/index.html" if path in ("/", "") else path
        if path not in ("/index.html", "/app.js", "/style.css"):
            self.send_error(404)
            return
        file_path = ROOT / path.lstrip("/")
        mime = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}[file_path.suffix]
        content = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        request_path = urlsplit(self.path).path
        if request_path not in ("/api/pair", "/api/control", "/api/download"):
            self.send_error(404)
            return
        host_header = self.headers.get("Host", "")
        host = self._request_host()
        if host not in ALLOWED_HOSTS or host_header.rsplit(":", 1)[-1] != str(PORT):
            self.send_json({"error": "Request must come from this dashboard"}, 403)
            return
        if request_path == "/api/pair":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
                data = json.loads(self.rfile.read(length) or b"{}")
                supplied = str(data.get("code", ""))
                if not re.fullmatch(r"\d{4}", supplied):
                    self.send_json({"error": "Enter the four-digit code shown on Linux"}, 400)
                    return
                valid, retry_after = verify_pair_code(self.client_address[0], supplied)
                if retry_after:
                    self.send_json({"error": "Too many incorrect codes. Try again in five minutes."}, 429)
                    return
                if not valid:
                    self.send_json({"error": "That four-digit code is incorrect"}, 401)
                    return
                self.send_json({"ok": True, "token": ACCESS_TOKEN})
            except Exception as exc:
                self.send_json({"error": str(exc)[:200]}, 400)
            return
        origin = urlsplit(self.headers.get("Origin", ""))
        origin_host = (origin.hostname or "").lower()
        if origin.scheme != "http" or origin.netloc != host_header or origin_host != host:
            self.send_json({"error": "Request must come from this dashboard"}, 403)
            return
        if not self._authorized():
            self.send_json({"error": "This device is not paired with Live Download"}, 401)
            return
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 4096)
            data = json.loads(self.rfile.read(length) or b"{}")
            if request_path == "/api/download":
                result = DOWNLOADS.start(str(data.get("url", "")))
                self.send_json({"ok": True, **result}, 202)
                return
            action = str(data.get("action", ""))
            identifier = str(data.get("appid", ""))
            if identifier.startswith("download:"):
                DOWNLOADS.control(action, identifier)
            elif action in ("pause", "resume-all") and not identifier:
                changed = DOWNLOADS.control_all("pause" if action == "pause" else "resume")
                try:
                    control_steam(action, None)
                except Exception:
                    if not changed:
                        raise
            else:
                appid = int(identifier) if identifier else None
                control_steam(action, appid)
            self.send_json({"ok": True})
        except Exception as exc:
            self.send_json({"error": str(exc)}, 503)


def main():
    # Steam checks this marker when it starts. It only affects the next Steam
    # launch, so we do not interrupt a client update that is already running.
    debug_marker = HOME / ".steam/root/.cef-enable-remote-debugging"
    try:
        debug_marker.parent.mkdir(parents=True, exist_ok=True)
        debug_marker.touch(exist_ok=True)
    except OSError as exc:
        print(f"Could not enable Steam's local download bridge: {exc}", flush=True)
    server = ThreadingHTTPServer((BIND_HOST, PORT), Handler)
    server.daemon_threads = True
    url = f"http://{HOST}:{PORT}"
    print(f"Live Download is available at {url}", flush=True)
    for address in LAN_ADDRESSES:
        print(f"Same-network access is available at http://{address}:{PORT}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
