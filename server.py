"""Local-first iShield Key inventory and assignment MVP.

Only runs on loopback. Device interaction is read-only except for the
explicit password output rate setting; Passkey enumeration only reads metadata.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

FROZEN = bool(getattr(sys, "frozen", False))
BASE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
RESOURCE_BASE = Path(getattr(sys, "_MEIPASS", BASE))
STATIC_BASE = RESOURCE_BASE
DB_PATH = BASE / "ishield_inventory.sqlite3"
DEFAULT_CLI = BASE / "vendor" / "iKMcli.exe"


def resolve_cli_path() -> Path:
    configured = os.environ.get("IKMCLI_PATH", "").strip()
    if configured and Path(configured).is_file():
        return Path(configured)
    bundled_candidates = [RESOURCE_BASE / "vendor" / "iKMcli" / "iKMcli.exe",
                          RESOURCE_BASE / "vendor" / "iKMcli.exe"]
    for candidate in bundled_candidates:
        if candidate.is_file():
            return candidate
    if DEFAULT_CLI.is_file():
        return DEFAULT_CLI
    downloads = Path.home() / "Downloads"
    candidates = [folder / "iShield_Key_Management_Kit_Windows" / "iKMcli" / "iKMcli.exe"
                  for folder in downloads.glob("iShield_Key_Management_Kit_Windows*")]
    candidates = [candidate for candidate in candidates if candidate.is_file()]
    return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else Path(configured or DEFAULT_CLI)


CLI_PATH = resolve_cli_path()
PORT = int(os.environ.get("ISHIELD_MANAGER_PORT", "8766"))
CONNECTED_DEVICES: list[dict] = []


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def normalize_serial(value: str) -> str:
    """Make formatting-only differences compare as the same device serial."""
    return re.sub(r"[\s:-]+", "", value).upper()


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        serial TEXT NOT NULL UNIQUE,
        label TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '',
        department TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT '庫存',
        source TEXT NOT NULL DEFAULT '人工登記', last_seen TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        serial TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS passkey_scans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        serial TEXT NOT NULL,
        scanned_at TEXT NOT NULL,
        item_count INTEGER NOT NULL DEFAULT 0
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS service_registrations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        serial TEXT NOT NULL,
        rp_id TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT '裝置 Passkey 掃描',
        first_seen TEXT NOT NULL,
        last_seen TEXT NOT NULL,
        last_scan_id INTEGER NOT NULL,
        presence TEXT NOT NULL DEFAULT 'latest',
        UNIQUE(serial, rp_id)
    )""")
    conn.commit()
    return conn


def cli_call(*args: str, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    if not CLI_PATH.is_file():
        raise FileNotFoundError(f"找不到 iKMcli：{CLI_PATH}\n請設定環境變數 IKMCLI_PATH。")
    return subprocess.run([str(CLI_PATH), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, check=False)


def list_fido_paths() -> tuple[list[str], str]:
    result = cli_call("list", "--fido-path")
    raw = "\n".join(x for x in (result.stdout, result.stderr) if x).strip()
    if result.returncode != 0:
        return [], raw
    ignored = ("fido device paths:", "smartcard readers:", "usage:", "options:")
    paths = [line.strip() for line in result.stdout.splitlines()
             if line.strip() and line.strip().lower() not in ignored
             and not line.strip().lower().startswith(("no fido", "run with"))]
    return paths, raw


def extract_rp_ids(output: str) -> list[str]:
    """Extract service domains only; never persist CLI output or credential IDs."""
    candidates: list[str] = []
    labeled = re.compile(r"(?i)(?:rp\s*id|relying\s*party(?:\s*id)?|domain)\s*[:=]\s*([^\s,;]+)")
    for value in labeled.findall(output):
        candidates.append(value.strip(" \t\r\n\"'<>[](){}.,;"))
    if not candidates:
        # CLI versions may render a table instead of labeled fields. Keep only
        # domain-shaped values; discard URLs' paths, emails, and other fields.
        candidates.extend(re.findall(r"(?i)(?<![A-Z0-9_@-])(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,63}(?![A-Z0-9_-])", output))
    domains: list[str] = []
    for candidate in candidates:
        candidate = candidate.lower().rstrip(".")
        if candidate.startswith("http://") or candidate.startswith("https://"):
            candidate = urlparse(candidate).hostname or ""
        if candidate and "." in candidate and candidate not in domains:
            domains.append(candidate)
    return domains


def scan_passkeys(serial: str, pin: str) -> tuple[list[str], str]:
    """Enumerate discoverable credentials on exactly one attached iShield Key."""
    if not pin or len(pin) > 256 or "\x00" in pin or "\n" in pin or "\r" in pin:
        raise ValueError("請輸入有效的 FIDO PIN。")
    devices, _ = scan_devices()
    if len(devices) != 1:
        raise RuntimeError("請只連接一把 iShield Key，重新掃描裝置後再盤點，避免服務清單記到錯誤的金鑰。")
    if normalize_serial(devices[0]["serial"]) != normalize_serial(serial):
        raise RuntimeError("目前連接的金鑰與所選序號不一致，請重新掃描裝置。")
    paths, _ = list_fido_paths()
    if len(paths) != 1:
        raise RuntimeError("iKMcli 未能唯一辨識 FIDO 裝置。請確認只連接一把 iShield Key，並重新掃描。")
    # iKMcli requires --pin as an argument. This value is never logged or saved
    # by this application, and the raw CLI output is never returned to the UI.
    result = cli_call("fido", "--list-passkeys", "--pin", pin, "--fido-path", paths[0], timeout=60)
    if result.returncode != 0:
        text = (result.stdout + "\n" + result.stderr).lower()
        if "pin" in text and any(word in text for word in ("invalid", "wrong", "incorrect", "failed")):
            raise RuntimeError("FIDO PIN 驗證失敗；請確認 PIN 後再試。")
        if "pin" in text and ("retry" in text or "attempt" in text):
            raise RuntimeError("FIDO PIN 驗證失敗，或金鑰要求管理員權限。請確認 PIN 與裝置狀態。")
        raise RuntimeError("iKMcli 無法列出此金鑰的 Passkey。請確認 FIDO 功能已啟用、PIN 正確，且目前 Windows 帳號有足夠權限。")
    output = "\n".join(x for x in (result.stdout, result.stderr) if x)
    domains = extract_rp_ids(output)
    if domains:
        return domains, ""
    if re.search(r"(?i)(no\s+(?:passkeys?|credentials?)|(?:passkeys?|credentials?)\s*:\s*0|empty\s+(?:passkey|credential))", output):
        return [], ""
    raise RuntimeError("iKMcli 已完成，但輸出格式無法安全辨識服務網域；沒有保存掃描結果。")


def scan_devices() -> tuple[list[dict], str]:
    result = cli_call("list", "--reader")
    raw = "\n".join(x for x in (result.stdout, result.stderr) if x).strip()
    if result.returncode != 0:
        return [], raw or f"iKMcli 結束代碼：{result.returncode}"

    # The CLI prints one smart-card reader per line. Query each reader for its
    # serial; do not register a device if the CLI output cannot identify it.
    headers = {"smartcard readers:", "fido device paths:"}
    candidates = [line.strip() for line in result.stdout.splitlines()
                  if line.strip() and line.strip().lower() not in headers
                  and not line.lower().startswith(("usage:", "options:", "no smartcard", "run with"))]
    found: list[dict] = []
    seen_serials: set[str] = set()
    for reader in candidates:
        info = cli_call("info", "--serial", "--reader", reader)
        serial_text = (info.stdout or "").strip()
        match = re.search(r"(?i)(?:serial(?:\s+number)?\s*[:=]\s*)?([A-F0-9]{6,})\s*$", serial_text)
        serial = match.group(1) if match else ""
        serial_key = normalize_serial(serial)
        if info.returncode == 0 and serial and serial_key not in seen_serials:
            found.append({"serial": serial, "reader": reader})
            seen_serials.add(serial_key)
    return found, raw


class Handler(BaseHTTPRequestHandler):
    server_version = "iShieldLocalManager/0.1"

    def _json(self, payload: object, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        length = min(int(self.headers.get("Content-Length", "0")), 100_000)
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _local_only(self) -> bool:
        host = self.headers.get("Host", "").split(":")[0].lower()
        if host not in {"127.0.0.1", "localhost", "[::1]"}:
            self._json({"error": "此工具只接受本機連線。"}, 403)
            return False
        return True

    def do_GET(self) -> None:
        if not self._local_only():
            return
        route = urlparse(self.path).path
        if route == "/api/state":
            with db() as conn:
                keys = [dict(row) for row in conn.execute("SELECT * FROM keys ORDER BY updated_at DESC")]
                events = [dict(row) for row in conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100")]
                service_registrations = [dict(row) for row in conn.execute(
                    "SELECT * FROM service_registrations ORDER BY last_seen DESC, rp_id")]
                passkey_scans = [dict(row) for row in conn.execute(
                    "SELECT s.* FROM passkey_scans s JOIN (SELECT serial, MAX(id) AS id FROM passkey_scans GROUP BY serial) latest ON latest.id=s.id ORDER BY s.id DESC")]
            self._json({"keys": keys, "events": events, "connected_devices": CONNECTED_DEVICES,
                        "cli_exists": CLI_PATH.is_file(), "service_registrations": service_registrations,
                        "passkey_scans": passkey_scans})
            return
        filename = "index.html" if route in ("/", "/index.html") else route.lstrip("/")
        target = (STATIC_BASE / filename).resolve()
        if STATIC_BASE.resolve() not in target.parents or not target.is_file():
            self.send_error(404)
            return
        content = target.read_bytes()
        content_type = "text/html; charset=utf-8" if target.suffix == ".html" else "text/plain; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        if not self._local_only():
            return
        route = urlparse(self.path).path
        try:
            if route == "/api/scan":
                devices, raw = scan_devices()
                global CONNECTED_DEVICES
                CONNECTED_DEVICES = devices
                stamped = now()
                with db() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    for device in devices:
                        serial_key = normalize_serial(device["serial"])
                        existing = next((row for row in conn.execute("SELECT id, serial FROM keys")
                                         if normalize_serial(row["serial"]) == serial_key), None)
                        if existing:
                            serial = existing["serial"]
                            conn.execute("UPDATE keys SET last_seen=?, updated_at=? WHERE id=?",
                                         (stamped, stamped, existing["id"]))
                        else:
                            serial = device["serial"]
                            conn.execute("""INSERT INTO keys(serial, label, source, last_seen, created_at, updated_at)
                                VALUES(?, ?, 'CLI 掃描', ?, ?, ?)""",
                                (serial, device["reader"], stamped, stamped, stamped))
                        conn.execute("INSERT INTO events(serial, action, details, created_at) VALUES(?, '掃描到裝置', ?, ?)",
                                      (serial, device["reader"], stamped))
                self._json({"devices": devices, "raw": raw, "message": f"掃描完成，辨識到 {len(devices)} 把裝置。"})
                return
            if route == "/api/scan-passkeys":
                data = self._body()
                serial = str(data.get("serial", "")).strip()
                pin = str(data.get("pin", ""))
                if not serial:
                    self._json({"error": "請先選擇已連接的 iShield Key。"}, 400)
                    return
                try:
                    domains, _ = scan_passkeys(serial, pin)
                except RuntimeError as exc:
                    self._json({"error": str(exc)}, 422)
                    return
                stamped = now()
                with db() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    registered = conn.execute("SELECT serial FROM keys WHERE serial=?", (serial,)).fetchone()
                    if not registered:
                        self._json({"error": "此金鑰尚未登記在資產清冊中。"}, 404)
                        return
                    cur = conn.execute("INSERT INTO passkey_scans(serial,scanned_at,item_count) VALUES(?,?,?)",
                                       (serial, stamped, len(domains)))
                    scan_id = cur.lastrowid
                    conn.execute("UPDATE service_registrations SET presence='not_seen_latest_scan' WHERE serial=?",
                                 (serial,))
                    for domain in domains:
                        conn.execute("""INSERT INTO service_registrations
                            (serial,rp_id,source,first_seen,last_seen,last_scan_id,presence)
                            VALUES(?,?,'裝置 Passkey 掃描',?,?,?,'latest')
                            ON CONFLICT(serial,rp_id) DO UPDATE SET
                                last_seen=excluded.last_seen,last_scan_id=excluded.last_scan_id,presence='latest'""",
                            (serial, domain, stamped, stamped, scan_id))
                    conn.execute("INSERT INTO events(serial,action,details,created_at) VALUES(?,?,?,?)",
                                 (serial, "自動盤點服務註冊", f"列出 {len(domains)} 個可探索 Passkey 的服務網域", stamped))
                self._json({"ok": True, "serial": serial, "domains": domains, "scanned_at": stamped,
                            "count": len(domains), "message": f"盤點完成，列出 {len(domains)} 個服務網域。"})
                return
            if route == "/api/password-output-rate":
                data = self._body()
                reader = str(data.get("reader", ""))
                try:
                    rate = int(data.get("rate", 0))
                except (TypeError, ValueError):
                    self._json({"error": "輸出間隔必須是 1 到 255 的整數毫秒。"}, 400)
                    return
                if not 1 <= rate <= 255:
                    self._json({"error": "輸出間隔必須介於 1 到 255 毫秒。"}, 400)
                    return
                device = next((item for item in CONNECTED_DEVICES if item["reader"] == reader), None)
                if not device:
                    self._json({"error": "請先掃描裝置，並選擇目前連接的 iShield Key。"}, 409)
                    return
                result = cli_call("password", "--set-output-rate", str(rate), "--reader", reader)
                output = "\n".join(item for item in (result.stdout.strip(), result.stderr.strip()) if item)
                if result.returncode != 0:
                    self._json({"error": output or f"iKMcli 結束代碼：{result.returncode}"}, 422)
                    return
                stamped = now()
                with db() as conn:
                    conn.execute("INSERT INTO events(serial,action,details,created_at) VALUES(?,?,?,?)",
                                 (device["serial"], "設定密碼輸出速度", f"每鍵間隔 {rate} ms", stamped))
                self._json({"ok": True, "message": f"已將 {device['serial']} 的密碼輸出間隔設為 {rate} ms。"})
                return
            if route == "/api/keys":
                data = self._body()
                serial = str(data.get("serial", "")).strip()
                if not serial:
                    self._json({"error": "序號不可空白。"}, 400)
                    return
                stamped = now()
                with db() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    serial_key = normalize_serial(serial)
                    duplicate = next((row["serial"] for row in conn.execute("SELECT serial FROM keys")
                                      if normalize_serial(row["serial"]) == serial_key), None)
                    if duplicate:
                        self._json({"error": f"序號「{duplicate}」已登記；同一把金鑰只能有一筆資產紀錄。"}, 409)
                        return
                    conn.execute("INSERT INTO keys(serial,label,owner,department,status,source,created_at,updated_at) VALUES(?,?,?,?,?,'人工登記',?,?)",
                                 (serial, str(data.get("label", "")).strip(), str(data.get("owner", "")).strip(),
                                  str(data.get("department", "")).strip(), str(data.get("status", "庫存")), stamped, stamped))
                    conn.execute("INSERT INTO events(serial,action,details,created_at) VALUES(?,?,?,?)",
                                 (serial, "新增資產", "人工登記", stamped))
                self._json({"ok": True})
                return
            if route.startswith("/api/keys/"):
                key_id = int(route.rsplit("/", 1)[1])
                data = self._body()
                owner, department, status = (str(data.get(k, "")).strip() for k in ("owner", "department", "status"))
                stamped = now()
                with db() as conn:
                    row = conn.execute("SELECT serial,owner,status FROM keys WHERE id=?", (key_id,)).fetchone()
                    if not row:
                        self._json({"error": "找不到這把金鑰。"}, 404)
                        return
                    conn.execute("UPDATE keys SET owner=?,department=?,status=?,updated_at=? WHERE id=?",
                                 (owner, department, status, stamped, key_id))
                    action = "回收" if status == "庫存" and row["status"] != "庫存" else "更新指派"
                    details = f"持有人：{row['owner'] or '未指派'} → {owner or '未指派'}；狀態：{row['status']} → {status}"
                    conn.execute("INSERT INTO events(serial,action,details,created_at) VALUES(?,?,?,?)",
                                 (row["serial"], action, details, stamped))
                self._json({"ok": True})
                return
            self._json({"error": "找不到此 API。"}, 404)
        except sqlite3.IntegrityError:
            self._json({"error": "此序號已存在。"}, 409)
        except (ValueError, json.JSONDecodeError) as exc:
            self._json({"error": str(exc)}, 400)
        except (OSError, subprocess.TimeoutExpired) as exc:
            self._json({"error": str(exc)}, 500)

    def log_message(self, fmt: str, *args: object) -> None:
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))


if __name__ == "__main__":
    with db():
        pass
    httpd = None
    for candidate_port in range(PORT, PORT + 100):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", candidate_port), Handler)
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit("找不到可用的本機連接埠。")
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    print(f"iShield Key 管理台已啟動：{url}")
    print(f"資料保存在：{DB_PATH}")
    print("關閉此視窗即可停止。")
    webbrowser.open(url, new=2)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
        sys.exit(0)
