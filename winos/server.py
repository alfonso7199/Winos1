"""Servidor HTTP local de Winos: API para la app del iPhone y para la ventana del PC."""
from __future__ import annotations

import io
import json
import mimetypes
import os
import re
import shutil
import socket
import socketserver
import threading
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

import ssl

from .core import (APP_NAME, ASSETS_DIR, CHUNK, OUTBOX_DIR, UI_DIR, VERSION, ClipboardWatch, Config,
                   ReceiveNotifier, Store, claim_unique_path, ensure_extension, human_size,
                   is_within, log, open_safely, sanitize_filename, toast)
from .security import Pairing, RateLimiter
from .i18n import LANG, STRINGS, t


@dataclass
class Context:
    cfg: Config
    store: Store
    pairing: Pairing
    clip: ClipboardWatch
    fingerprint: str = ""
    auth_limiter: RateLimiter = field(default_factory=lambda: RateLimiter(max_fails=20, window=600, block=900))
    notifier: ReceiveNotifier = field(default_factory=ReceiveNotifier)
    network: dict = field(default_factory=lambda: {"ips": [], "mdns": None, "host": ""})
    show_window: Callable[[], None] = lambda: None
    quit_app: Callable[[], None] = lambda: None
    choose_folder: Callable[[str], str | None] = lambda initial: None
    get_autostart: Callable[[], bool] = lambda: False
    set_autostart: Callable[[bool], None] = lambda on: None
    on_settings: Callable[[], None] = lambda: None


class ClientGone(Exception):
    pass


class WinosServer(ThreadingHTTPServer):
    """Dos instancias: la de la red (solo TLS, para el iPhone) y la local 127.0.0.1 (ventana del PC)."""
    allow_reuse_address = False
    daemon_threads = True
    ctx: Context
    ssl_ctx: ssl.SSLContext | None = None
    local_ui = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "winos", self.server_address[1]

    def finish_request(self, request, client_address):
        # El saludo TLS se hace en el hilo de cada conexión: un cliente lento no bloquea a los demás.
        if self.ssl_ctx is None:
            return super().finish_request(request, client_address)
        request.settimeout(15)
        try:
            tls = self.ssl_ctx.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError):
            return
        try:
            tls.settimeout(120)
            super().finish_request(tls, client_address)
        finally:
            try:
                tls.close()
            except OSError:
                pass


def queue_paths(ctx: Context, paths: list[str]) -> list[dict]:
    """Deja archivos (o carpetas comprimidas) listos para el iPhone."""
    items = []
    for raw in paths:
        p = Path(raw)
        try:
            if p.is_file():
                items.append(ctx.store.add_outbox(p))
            elif p.is_dir():
                OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
                target = claim_unique_path(OUTBOX_DIR, f"{p.name or 'carpeta'}.zip")
                target.unlink()
                archive = shutil.make_archive(str(target.with_suffix("")), "zip", root_dir=p.parent, base_dir=p.name)
                items.append(ctx.store.add_outbox(Path(archive), temp=True))
        except OSError as e:
            log(f"no pude añadir {p}: {e}")
    for i in items:
        ctx.store.add_history(kind="file", direction="out", name=i["name"], size=i["size"], path=i["path"],
                              status="waiting", outbox_id=i["id"])
    return items


def qr_svg(text: str) -> str:
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2,
                      error_correction=qrcode.constants.ERROR_CORRECT_M)
    return re.sub(r"^<\?xml[^>]*>\s*", "", img.to_string(encoding="unicode"))


def notify_ready(items: list[dict]) -> None:
    n = len(items)
    what = items[0]["name"] if n == 1 else t("n_files", n=n)
    toast(t("t_ready"), t("t_ready_body", what=what), silent=True, tag="out")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"Winos/{VERSION}"
    server: WinosServer

    @property
    def ctx(self) -> Context:
        return self.server.ctx

    # ------------------------------------------------------------ utilidades
    def log_message(self, fmt, *args):
        if "/api/pc/state" not in self.path:
            log(f"{self.client_address[0]} {fmt % args}")

    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        if not getattr(self, "_body_done", True):
            # descarta un cuerpo pequeño sin leer para responder limpio (con TLS, cerrar sin leer corta la respuesta)
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if 0 <= length <= 65536 and "chunked" not in (self.headers.get("Transfer-Encoding") or "").lower():
                    self.rfile.read(length)
                    self._body_done = True
            except (ValueError, OSError):
                pass
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if not getattr(self, "_body_done", True):
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def fail(self, status: int, msg: str, **extra) -> None:
        self.send_json({"ok": False, "error": msg, **extra}, status)

    def parsed(self):
        u = urllib.parse.urlsplit(self.path)
        return urllib.parse.unquote(u.path), urllib.parse.parse_qs(u.query)

    def is_local(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return (self.server.local_ui and self.client_address[0] in ("127.0.0.1", "::1")
                and host.split(":")[0] in ("localhost", "127.0.0.1", "[::1]"))

    def pc_write_allowed(self) -> bool:
        # cabecera propia: una web cualquiera abierta en el navegador no puede llamar a estas rutas
        return self.is_local() and self.headers.get("X-Winos-Pc") == "1"

    def blocked(self) -> int:
        return self.ctx.auth_limiter.retry_after(self.client_address[0])

    def device(self) -> tuple[str, dict] | None:
        auth = self.headers.get("Authorization") or ""
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        found = self.ctx.store.device_for_token(token)
        if not found:
            if self.ctx.auth_limiter.fail(self.client_address[0]):
                log(f"{self.client_address[0]} bloqueado por demasiados intentos sin token válido")
        if found:
            self.ctx.store.seen(found[0])
            name = urllib.parse.unquote(self.headers.get("X-Winos-Device-Name") or "").strip()[:60]
            if name and name != found[1]["name"]:
                with self.ctx.store.lock:
                    found[1]["name"] = name
                    self.ctx.store._save("devices")
        return found

    def read_body(self, sink, limit: int | None = None) -> int:
        total = 0

        def put(chunk: bytes):
            nonlocal total
            total += len(chunk)
            if limit is not None and total > limit:
                raise ValueError("demasiado grande")
            sink.write(chunk)

        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            while True:
                line = self.rfile.readline(65537)
                if not line:
                    raise ClientGone()
                size = int(line.split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline(65537) not in (b"\r\n", b"\n", b""):
                        pass
                    break
                remaining = size
                while remaining:
                    chunk = self.rfile.read(min(remaining, CHUNK))
                    if not chunk:
                        raise ClientGone()
                    put(chunk)
                    remaining -= len(chunk)
                self.rfile.readline()
        else:
            remaining = int(self.headers.get("Content-Length") or 0)
            while remaining:
                chunk = self.rfile.read(min(remaining, CHUNK))
                if not chunk:
                    raise ClientGone()
                put(chunk)
                remaining -= len(chunk)
        self._body_done = True
        return total

    def read_json(self, limit: int = 1 << 20) -> dict:
        buf = io.BytesIO()
        self.read_body(buf, limit)
        raw = buf.getvalue()
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("se esperaba un objeto JSON")
        return data

    def request_filename(self, q) -> str:
        raw = (q.get("name") or [""])[0] or self.headers.get("X-Filename") or ""
        if "%" in raw:
            return urllib.parse.unquote(raw)
        try:
            return raw.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return raw

    def serve_path(self, path: Path, ctype: str | None = None, download_name: str | None = None) -> bool:
        size = path.stat().st_size
        ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        start, end, status = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
        if m and size:
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            elif m.group(2):
                start = max(0, size - int(m.group(2)))
            if start > end or start >= size:
                self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
                return False
            status = 206
        length = end - start + 1 if size else 0
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download_name:
            ascii_name = download_name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
            self.send_header("Content-Disposition",
                             f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{urllib.parse.quote(download_name)}")
        self.end_headers()
        if self.command == "HEAD":
            return False
        with open(path, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining:
                chunk = f.read(min(remaining, CHUNK))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)
        return start == 0 and end == size - 1

    def serve_static(self, folder: Path, name: str) -> None:
        path = (folder / name).resolve()
        if not name or not path.is_file() or not is_within(path, folder):
            return self.fail(404, "no encontrado")
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self._send(200, path.read_bytes(), ctype)

    # ------------------------------------------------------------ despacho
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._body_done = True
        self._guard(self.route_get)

    def do_POST(self):
        self._body_done = False
        self._guard(self.route_post)

    def _guard(self, fn):
        try:
            fn()
        except (ConnectionError, ClientGone):
            self.close_connection = True
        except ValueError as e:
            try:
                self.fail(400, str(e))
            except Exception:
                pass
        except Exception as e:
            log(f"error {self.command} {self.path}: {e!r}")
            try:
                self.fail(500, "Error interno")
            except Exception:
                pass

    # ------------------------------------------------------------ GET
    def route_get(self):
        path, q = self.parsed()
        ctx = self.ctx

        # ventana del PC
        if path in ("/", "/app", "/app/"):
            if not self.is_local():
                return self.fail(404, "no encontrado")
            if path != "/app/":
                return self._send(302, b"", "text/plain", {"Location": "/app/"})
            return self.serve_static(UI_DIR, "index.html")
        if path.startswith("/app/"):
            if not self.is_local():
                return self.fail(404, "no encontrado")
            name = path[len("/app/"):]
            if name == "strings":
                return self.send_json({"lang": LANG, "strings": STRINGS})
            if name.startswith("assets/"):
                return self.serve_static(ASSETS_DIR, name[len("assets/"):])
            return self.serve_static(UI_DIR, name)
        if path.startswith("/api/pc/"):
            if not self.is_local():
                return self.fail(403, "Solo desde este PC")
            if path == "/api/pc/ping":
                return self.send_json({"ok": True, "app": APP_NAME, "v": 2})
            if path == "/api/pc/state":
                return self.send_json(self.pc_state())
            return self.fail(404, "no encontrado")
        if self.server.local_ui:  # el servidor local sin cifrar no sirve la API del iPhone
            return self.fail(404, "no encontrado")

        # API del iPhone (solo por TLS)
        wait = self.blocked()
        if wait:
            return self.fail(429, "Demasiados intentos. Espera unos minutos.", retry_after=wait)
        if path == "/api/v2/info":
            return self.send_json({"app": "winos", "id": ctx.cfg["pc_id"], "name": ctx.cfg["pc_name"],
                                   "version": VERSION})
        if not path.startswith("/api/v2/"):
            return self.fail(404, "no encontrado")
        found = self.device()
        if not found:
            return self.fail(401, "Este iPhone ya no está emparejado con el PC.")
        dev_id, dev = found

        if path == "/api/v2/hello":
            clip = ctx.clip.snapshot()
            return self.send_json({
                "pc": {"id": ctx.cfg["pc_id"], "name": ctx.cfg["pc_name"]},
                "clipboard_sync": ctx.cfg["clipboard_sync"],
                "clipboard": {"changed_at": clip["changed_at"], "origin": clip["origin"],
                              "has_text": bool(clip["text"])},
                "outbox": [self.outbox_payload(i, dev_id) for i in ctx.store.outbox_items()
                           if dev_id not in i["delivered"]],
            })
        if path == "/api/v2/clipboard":
            return self.send_json(ctx.clip.snapshot())
        if path == "/api/v2/outbox":
            return self.send_json({"items": [self.outbox_payload(i, dev_id) for i in ctx.store.outbox_items()]})
        m = re.match(r"^/api/v2/outbox/([0-9a-f]{12})/(content|thumb)$", path)
        if m:
            item = ctx.store.outbox_get(m.group(1))
            if not item or not Path(item["path"]).is_file():
                return self.fail(404, "Ya no está disponible en el PC.")
            if m.group(2) == "thumb":
                return self.send_thumb(item)
            if self.serve_path(Path(item["path"]), item["type"], item["name"]):
                self.delivered(item, dev_id, dev)
            return
        return self.fail(404, "no encontrado")

    def outbox_payload(self, item: dict, dev_id: str) -> dict:
        return {"id": item["id"], "name": item["name"], "size": item["size"], "type": item["type"],
                "added": item["added"], "delivered": dev_id in item["delivered"]}

    def delivered(self, item: dict, dev_id: str, dev: dict) -> None:
        if self.ctx.store.mark_delivered(item["id"], dev_id):
            with self.ctx.store.lock:
                for h in self.ctx.store.history:
                    if h.get("outbox_id") == item["id"]:
                        h["status"] = "delivered"
                        h["device"] = dev["name"]
                self.ctx.store._save("history")

    def send_thumb(self, item: dict):
        try:
            from PIL import Image, ImageOps
            with Image.open(item["path"]) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail((300, 300))
                buf = io.BytesIO()
                im.convert("RGB").save(buf, "JPEG", quality=82)
            return self._send(200, buf.getvalue(), "image/jpeg", {"Cache-Control": "max-age=3600"})
        except Exception:
            return self.fail(404, "sin miniatura")

    # ------------------------------------------------------------ POST
    def route_post(self):
        path, q = self.parsed()
        ctx = self.ctx

        if path.startswith("/api/pc/"):
            if not self.pc_write_allowed():
                return self.fail(403, "Solo desde la ventana de Winos")
            return self.route_pc_post(path, q)

        if self.server.local_ui or not path.startswith("/api/v2/"):
            return self.fail(404, "no encontrado")
        wait = self.blocked()
        if wait:
            return self.fail(429, "Demasiados intentos. Espera unos minutos.", retry_after=wait)

        if path == "/api/v2/pair/claim":
            data = self.read_json(limit=4096)
            token, err, wait = ctx.pairing.claim(
                str(data.get("secret") or ""), str(data.get("device_id") or "").strip(),
                str(data.get("device_name") or "iPhone")[:60], str(data.get("model") or "")[:40],
                self.client_address[0])
            if not token:
                if err == "blocked":
                    return self.fail(429, "Demasiados intentos. Espera unos minutos.", code=err, retry_after=wait)
                return self.fail(403, "Este código ya no vale. Genera otro en el PC.", code=err)
            return self.send_json({"token": token, "pc": {"id": ctx.cfg["pc_id"], "name": ctx.cfg["pc_name"]}})

        found = self.device()
        if not found:
            return self.fail(401, "Este iPhone ya no está emparejado con el PC.")
        dev_id, dev = found

        if path == "/api/v2/files":
            return self.receive_file(q, dev)
        if path == "/api/v2/clipboard":
            data = self.read_json(limit=2_000_000)
            text = str(data.get("text") or "")
            if not text.strip():
                return self.fail(400, "Texto vacío")
            ctx.clip.set_from_iphone(text)
            is_link = bool(re.fullmatch(r"https?://\S+", text.strip()))
            ctx.store.add_history(kind="link" if is_link else "text", direction="in", name=text.strip()[:300],
                                  size=len(text), device=dev["name"])
            if is_link:
                toast(t("t_link"), text.strip()[:140], launch=text.strip(),
                      buttons=[(t("b_open_link"), text.strip())], tag="clip", silent=True)
            elif data.get("notify", True):
                toast(t("t_clip"), text.strip()[:160], tag="clip", silent=True)
            return self.send_json({"ok": True, "link": is_link})
        m = re.match(r"^/api/v2/outbox/([0-9a-f]{12})/ack$", path)
        if m:
            self.read_json()
            item = ctx.store.outbox_get(m.group(1))
            if item:
                self.delivered(item, dev_id, dev)
            return self.send_json({"ok": True})
        if path == "/api/v2/unpair":
            self.read_json()
            ctx.store.remove_device(dev_id)
            log(f"{dev['name']} se ha desemparejado")
            return self.send_json({"ok": True})
        return self.fail(404, "no encontrado")

    def receive_into(self, folder: Path, q) -> Path:
        ctype = (self.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip().lower()
        name = ensure_extension(sanitize_filename(self.request_filename(q)), ctype)
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"~winos-{uuid.uuid4().hex[:8]}.part"
        try:
            with open(tmp, "wb") as f:
                self.read_body(f)
            final = claim_unique_path(folder, name)
            os.replace(tmp, final)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return final

    def receive_file(self, q, dev: dict):
        final = self.receive_into(Path(self.ctx.cfg["save_dir"]), q)
        size = final.stat().st_size
        log(f"recibido {final.name} ({human_size(size)}) de {dev['name']}")
        self.ctx.store.add_history(kind="file", direction="in", name=final.name, path=str(final), size=size,
                                   device=dev["name"])
        self.ctx.notifier.add(final, dev["name"])
        self.send_json({"ok": True, "name": final.name, "size": size})

    # ------------------------------------------------------------ ventana del PC
    def pc_state(self) -> dict:
        ctx = self.ctx
        now = time.time()
        devices = [{"id": k, "name": d["name"], "model": d.get("model", ""), "last_seen": d.get("last_seen", 0),
                    "online": now - d.get("last_seen", 0) < 45}
                   for k, d in sorted(ctx.store.devices.items(), key=lambda kv: -kv[1].get("last_seen", 0))]
        return {
            "version": VERSION, "rev": ctx.store.version,
            "pc": {"id": ctx.cfg["pc_id"], "name": ctx.cfg["pc_name"]},
            "network": {"ips": ctx.network["ips"][:3], "mdns": ctx.network["mdns"], "port": ctx.cfg["port"]},
            "settings": {"save_dir": ctx.cfg["save_dir"], "clipboard_sync": ctx.cfg["clipboard_sync"],
                         "autostart": ctx.get_autostart()},
            "devices": devices,
            "pairing": self.pairing_state(),
            "fingerprint": ctx.fingerprint,
            "history": ctx.store.history[:80],
            "outbox": [{"id": i["id"], "name": i["name"], "size": i["size"], "delivered": bool(i["delivered"])}
                       for i in ctx.store.outbox_items()],
            "now": now,
        }

    def pairing_state(self) -> dict | None:
        inv = self.ctx.pairing.active()
        payload = self.ctx.pairing.qr_payload() if inv else None
        if not inv or not payload:
            return None
        if self.ctx.network.get("qr_for") != payload:  # el SVG solo se genera una vez por QR
            self.ctx.network["qr_for"], self.ctx.network["qr_svg"] = payload, qr_svg(payload)
        return {"qr": self.ctx.network["qr_svg"], "expires": inv["expires"], "ttl": self.ctx.pairing.TTL}

    def route_pc_post(self, path: str, q):
        ctx = self.ctx
        if path == "/api/pc/upload":
            OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
            final = self.receive_into(OUTBOX_DIR, q)
            item = ctx.store.add_outbox(final, temp=True)
            ctx.store.add_history(kind="file", direction="out", name=item["name"], size=item["size"],
                                  path=item["path"], status="waiting", outbox_id=item["id"])
            return self.send_json({"ok": True})

        data = self.read_json()
        if path == "/api/pc/send":
            items = queue_paths(ctx, [str(p) for p in data.get("paths") or []])
            if items and data.get("notify"):
                notify_ready(items)
            return self.send_json({"ok": True, "count": len(items)})
        if path == "/api/pc/show":
            ctx.show_window()
            return self.send_json({"ok": True})
        if path == "/api/pc/remove":
            ctx.store.remove_outbox(data.get("id"))
            return self.send_json({"ok": True})
        if path == "/api/pc/open":
            if data.get("folder"):
                folder = Path(ctx.cfg["save_dir"])
                folder.mkdir(parents=True, exist_ok=True)
                os.startfile(folder)
                return self.send_json({"ok": True})
            target = Path(str(data.get("path") or ""))
            if str(target) not in ctx.store.history_paths() or not target.exists():
                return self.fail(404, "Ese archivo ya no está ahí.")
            open_safely(target, reveal=bool(data.get("reveal")))
            return self.send_json({"ok": True})
        if path == "/api/pc/copy":
            n = int(data.get("n") or 0)
            entry = next((h for h in ctx.store.history if h.get("n") == n), None)
            if entry and entry["kind"] in ("text", "link"):
                from .core import set_clipboard
                set_clipboard(entry["name"])
            return self.send_json({"ok": True})
        if path == "/api/pc/settings":
            if "clipboard_sync" in data:
                ctx.cfg.update(clipboard_sync=bool(data["clipboard_sync"]))
            if "autostart" in data:
                ctx.set_autostart(bool(data["autostart"]))
            if "pc_name" in data and str(data["pc_name"]).strip():
                ctx.cfg.update(pc_name=str(data["pc_name"]).strip()[:40])
                ctx.on_settings()
            if data.get("choose_folder"):
                chosen = ctx.choose_folder(ctx.cfg["save_dir"])
                if chosen:
                    ctx.cfg.update(save_dir=chosen)
            ctx.store._touch()
            return self.send_json({"ok": True})
        if path == "/api/pc/unpair":
            ctx.store.remove_device(str(data.get("id") or ""))
            return self.send_json({"ok": True})
        if path == "/api/pc/pair/new":
            ctx.pairing.new_invite()
            return self.send_json({"ok": True})
        if path == "/api/pc/pair/cancel":
            ctx.pairing.cancel()
            return self.send_json({"ok": True})
        if path == "/api/pc/clear-history":
            with ctx.store.lock:
                ctx.store.history = []
                ctx.store._save("history")
            return self.send_json({"ok": True})
        if path == "/api/pc/quit":
            self.send_json({"ok": True})
            threading.Thread(target=ctx.quit_app, daemon=True).start()
            return
        return self.fail(404, "no encontrado")
