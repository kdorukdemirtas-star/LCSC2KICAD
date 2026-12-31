#!/usr/bin/env python3
"""Local chat UI for easyeda2kicad. Serves on 127.0.0.1 only."""

from __future__ import annotations

import json
import secrets
import re
import subprocess
import threading
import os
from library_import import import_library
from transactions import identity
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HOST = "127.0.0.1"
PORT = 8765
LCSC_RE = re.compile(r"C[0-9]+", re.IGNORECASE)

TOKEN = secrets.token_urlsafe(32)
state = {"folder": "", "identity": None, "selection": ""}
import_lock = threading.Lock()


def pick_folder() -> str:
    script = 'POSIX path of (choose folder with prompt "KiCad library folder")'
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        err = (result.stderr or "").strip()
        if "User canceled" in err or result.returncode == 1:
            return ""
        raise RuntimeError(err or "Folder picker failed")
    return result.stdout.strip().rstrip("/")


def run_import(folder, ids, overwrite, expected=None):
    out = Path(folder)
    if out.is_symlink():
        raise RuntimeError("Choose a folder without symbolic links.")
    import_library(out / "easyeda2kicad", ids, overwrite, expected=expected)


def current_selection():
    return {"folder": state["folder"], "selection": state["selection"]}


INDEX = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>easyeda2kicad</title>
<style>
  :root {
    color-scheme: dark;
    --bg: #10140f;
    --panel: #1a2118;
    --line: #2c3828;
    --text: #e7f0e2;
    --muted: #93a58c;
    --accent: #c6f35c;
    --user: #243024;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    min-height: 100vh;
    font-family: ui-sans-serif, system-ui, sans-serif;
    background: var(--bg);
    color: var(--text);
    display: flex;
    flex-direction: column;
  }
  header {
    padding: 16px 20px;
    border-bottom: 1px solid var(--line);
    display: flex;
    justify-content: space-between;
    gap: 12px;
    align-items: center;
  }
  h1 { font-size: 16px; margin: 0; font-weight: 650; }
  .folder {
    color: var(--muted);
    font-size: 13px;
    max-width: 55vw;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  #log {
    flex: 1;
    overflow: auto;
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .msg {
    max-width: 720px;
    padding: 10px 12px;
    border-radius: 12px;
    line-height: 1.45;
    white-space: pre-wrap;
    font-size: 14px;
  }
  .bot { background: var(--panel); border: 1px solid var(--line); }
  .me { background: var(--user); align-self: flex-end; }
  form {
    display: flex;
    gap: 8px;
    padding: 12px 16px 16px;
    border-top: 1px solid var(--line);
  }
  input[type="text"] {
    flex: 1;
    background: var(--panel);
    color: var(--text);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 12px 14px;
    font: inherit;
  }
  button {
    background: var(--accent);
    color: #15200a;
    border: 0;
    border-radius: 10px;
    padding: 0 14px;
    font: inherit;
    font-weight: 650;
    cursor: pointer;
  }
  button.ghost {
    background: transparent;
    color: var(--text);
    border: 1px solid var(--line);
  }
  button:disabled { opacity: 0.5; cursor: wait; }
</style>
</head>
<body>
<header>
  <h1>easyeda2kicad</h1>
  <div class="folder" id="folder">No folder yet</div>
</header>
<div id="log"></div>
<form id="form">
  <button class="ghost" type="button" id="pick">Folder</button>
  <input id="text" type="text" autocomplete="off" placeholder="LCSC ids, like C2040 C20197" />
  <button type="submit" id="send">Import</button>
</form>
<script>
const log = document.getElementById("log");
const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
let selection = "";
const auth = {"X-Import-Key": token || ""};
const folderEl = document.getElementById("folder");
const text = document.getElementById("text");
const send = document.getElementById("send");
const pick = document.getElementById("pick");

function add(role, body) {
  const el = document.createElement("div");
  el.className = "msg " + (role === "me" ? "me" : "bot");
  el.textContent = body;
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
}

add("bot", "Point a folder, then send one or more LCSC ids (C2040). Symbol, footprint, and 3D model land in that folder as easyeda2kicad.kicad_sym, .pretty, and .3dshapes. Add the word overwrite to replace parts already in the library.");

if (!token) {
  add("bot", "Open the current private link from the terminal to start a session.");
  send.disabled = pick.disabled = true;
}

pick.onclick = async () => {
  pick.disabled = send.disabled = true;
  add("me", "Choose folder");
  try {
    const res = await fetch("/api/pick", { method: "POST", headers: auth });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Picker failed");
    if (!data.folder) {
      add("bot", "Folder picker closed.");
      return;
    }
    selection = data.selection;
    folderEl.textContent = folderEl.title = data.folder;
    add("bot", "Library output: " + data.folder);
  } catch (err) {
    add("bot", String(err.message || err));
  } finally {
    pick.disabled = send.disabled = false;
    text.focus();
  }
};

document.getElementById("form").onsubmit = async (event) => {
  event.preventDefault();
  const message = text.value.trim();
  if (!message || send.disabled) return;
  if (!selection) { add("bot", "Choose a folder first."); return; }
  text.value = "";
  add("me", message);
  send.disabled = pick.disabled = true;
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { ...auth, "X-Folder-Selection": selection, "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Import failed");
    add("bot", data.reply);

  } catch (err) {
    add("bot", String(err.message || err));
  } finally {
    send.disabled = pick.disabled = false;
    text.focus();
  }
};
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        nonce = getattr(self, "nonce", "")
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; script-src 'nonce-{nonce}'; "
                         f"style-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        super().end_headers()


    def log_message(self, fmt: str, *args) -> None:
        print("%s - %s" % (self.address_string(), fmt % args))

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        key = self.headers.get("X-Import-Key", "")
        return secrets.compare_digest(key.encode(), TOKEN.encode())

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/state" and not self.authorized():
            self._json(403, {"error": "Open the session link printed by server.py"})
            return
        if path == "/api/state":
            with import_lock:
                snapshot = current_selection()
            self._json(200, snapshot)
            return
        if path not in ("/", "/index.html"):
            self.send_error(404)
            return
        self.nonce = secrets.token_urlsafe(24)
        body = INDEX.replace("<script>", f'<script nonce="{self.nonce}">').replace(
            "<style>", f'<style nonce="{self.nonce}">').encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        origin = self.headers.get("Origin")
        if origin != f"http://{HOST}:{PORT}" or not self.authorized():
            self._json(403, {"error": "Invalid request origin"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 16384:
                raise ValueError()
        except ValueError:
            self._json(413, {"error": "Invalid or oversized request"})
            return
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode() or "{}")
            if not isinstance(data, dict):
                self._json(400, {"error": "Expected a JSON object"})
                return
        except (ValueError, RecursionError):
            self._json(400, {"error": "Bad JSON"})
            return

        if path == "/api/pick":
            try:
                chosen = pick_folder()
                if not chosen:
                    self._json(200, {"folder": "", "selection": ""})
                    return
                destination = Path(chosen).resolve(strict=True)
                if not destination.is_dir():
                    raise ValueError("Invalid directory")
                with import_lock:
                    state.update(folder=str(destination), identity=identity(destination),
                                 selection=secrets.token_urlsafe(24))
                    snapshot = current_selection()
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                self._json(500, {"error": "Could not select the folder."})
                return
            self._json(200, snapshot)
            return

        if path != "/api/chat":
            self.send_error(404)
            return

        if set(data) != {"message"} or not isinstance(data["message"], str):
            self._json(400, {"error": "Expected a single text message"})
            return
        message = data["message"]
        if "folder" in data or message.lower().startswith("folder "):
            self._json(400, {"error": "Use the folder picker to select a destination."})
            return
        ids = [m.upper() for m in LCSC_RE.findall(message)]
        if not ids or len(ids) > 20 or any(len(code) > 15 for code in ids):
            self._json(
                400,
                {"error": "Send LCSC ids such as C2040, or use the folder picker"},
            )
            return
        overwrite = bool(re.search(r"\boverwrite\b", message, re.IGNORECASE))
        selection = self.headers.get("X-Folder-Selection", "")
        try:
            with import_lock:
                if not selection or selection != state["selection"]:
                    self._json(409, {"error": "Folder selection expired. Choose the folder again."})
                    return
                folder = state["folder"]
                destination = Path(folder)
                if str(destination.resolve(strict=True)) != folder or identity(destination) != state["identity"]:
                    self._json(409, {"error": "Destination changed. Choose the folder again."})
                    return
                run_import(folder, ids, overwrite, expected=state["identity"])
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
            self._json(500, {"error": "Import failed. Check the destination, part IDs and locked importer."})
            return
        self._json(200, {"reply": f"Imported {', '.join(ids)} into {folder}"})


def main() -> None:
    os.umask(0o077)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Open this private session link: http://{HOST}:{PORT}/#{TOKEN}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
