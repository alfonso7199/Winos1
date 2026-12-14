"""Piezas comunes: rutas, configuración, registro, portapapeles, notificaciones, red y estado."""
from __future__ import annotations

import ctypes
import hashlib
import json
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from . import __version__

APP_NAME = "Winos"
VERSION = __version__
AUMID = "Winos.App"
SERVICE_TYPE = "_winos._tcp.local."
DEFAULT_PORT = 7979
CHUNK = 1 << 20
CREATE_NO_WINDOW = 0x08000000

FROZEN = getattr(sys, "frozen", False)
RES_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
if FROZEN:
    RES_DIR = RES_DIR / "winos"
UI_DIR = RES_DIR / "ui"
ASSETS_DIR = RES_DIR / "assets"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Winos"
OUTBOX_DIR = DATA_DIR / "outbox"
LOG_FILE = DATA_DIR / "winos.log"

for _mime, _ext in (("image/heic", ".heic"), ("image/heif", ".heif"), ("video/quicktime", ".mov")):
    mimetypes.add_type(_mime, _ext)
EXT_FOR_TYPE = {
    "image/heic": ".heic", "image/heif": ".heif", "image/jpeg": ".jpg", "image/png": ".png",
    "image/gif": ".gif", "image/webp": ".webp", "video/quicktime": ".mov", "video/mp4": ".mp4",
    "audio/mpeg": ".mp3", "audio/x-m4a": ".m4a", "audio/mp4": ".m4a", "application/pdf": ".pdf",
    "text/plain": ".txt", "application/zip": ".zip", "text/vcard": ".vcf", "text/x-vcard": ".vcf",
}
# Nunca se ejecutan al hacer clic en una notificación o en el registro: solo se muestran.
RISKY_EXT = {
    ".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
    ".msi", ".msp", ".lnk", ".scr", ".hta", ".cpl", ".jar", ".url", ".reg", ".pif", ".appref-ms",
}

# --------------------------------------------------------------------------- registro

_log_lock = threading.Lock()


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n"
    with _log_lock:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if LOG_FILE.exists() and LOG_FILE.stat().st_size > 2_000_000:
                LOG_FILE.replace(LOG_FILE.with_suffix(".old.log"))
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass
        if sys.stdout:
            try:
                sys.stdout.write(line)
                sys.stdout.flush()
            except Exception:
                pass


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text("utf-8-sig"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- utilidades de archivos

def downloads_dir() -> Path:
    try:
        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                        ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

        folder = GUID(0x374DE290, 0x123F, 0x4565,
                      (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
        out = ctypes.c_wchar_p()
        fn = ctypes.windll.shell32.SHGetKnownFolderPath
        fn.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                       ctypes.POINTER(ctypes.c_wchar_p)]
        if fn(ctypes.byref(folder), 0, None, ctypes.byref(out)) == 0 and out.value:
            path = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            return path
    except Exception:
        pass
    return Path.home() / "Downloads"


_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}


def sanitize_filename(name: str) -> str:
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip().strip(".").strip()
    if not name:
        name = f"iPhone {datetime.now():%Y-%m-%d %H.%M.%S}"
    stem, ext = os.path.splitext(name)
    if stem.upper() in _WIN_RESERVED:
        stem = "_" + stem
    return stem[:150] + ext[:20]


def ensure_extension(name: str, content_type: str) -> str:
    if os.path.splitext(name)[1]:
        return name
    ext = EXT_FOR_TYPE.get(content_type) or mimetypes.guess_extension(content_type or "") or ""
    return name + (".jpg" if ext in (".jpe", ".jpeg") else ext)


_unique_lock = threading.Lock()


def claim_unique_path(folder: Path, name: str) -> Path:
    stem, ext = os.path.splitext(name)
    with _unique_lock:
        candidate, i = folder / name, 1
        while candidate.exists():
            candidate = folder / f"{stem} ({i}){ext}"
            i += 1
        candidate.touch()
        return candidate


def is_within(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except (ValueError, OSError):
        return False


def open_safely(path: Path, reveal: bool = False) -> None:
    """Abre un archivo; los ejecutables (y si se pide, cualquiera) solo se señalan en el Explorador."""
    if path.is_dir():
        os.startfile(path)
    elif reveal or path.suffix.lower() in RISKY_EXT:
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        os.startfile(path)


# --------------------------------------------------------------------------- configuración

class Config:
    def __init__(self):
        self.path = DATA_DIR / "config.json"
        self.lock = threading.Lock()
        data = load_json(self.path, {})
        defaults = {
            "pc_id": uuid.uuid4().hex,
            "pc_name": socket.gethostname(),
            "port": DEFAULT_PORT,
            "ui_port": 7978,
            "save_dir": str(downloads_dir() / "iPhone"),
            "clipboard_sync": True,
        }
        changed = False
        for k, v in defaults.items():
            if k not in data:
                data[k] = v
                changed = True
        self.data = data
        if changed:
            self.save()

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update(self, **values) -> None:
        with self.lock:
            self.data.update(values)
            self.save()

    def save(self) -> None:
        save_json(self.path, self.data)


# --------------------------------------------------------------------------- portapapeles

CF_UNICODETEXT = 13
_clip_lock = threading.Lock()
_u32 = ctypes.windll.user32
_k32 = ctypes.windll.kernel32
_u32.OpenClipboard.argtypes = [wintypes.HWND]
_u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_u32.SetClipboardData.restype = wintypes.HANDLE
_u32.GetClipboardData.argtypes = [wintypes.UINT]
_u32.GetClipboardData.restype = wintypes.HANDLE
_u32.GetClipboardSequenceNumber.restype = wintypes.DWORD
_u32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
_k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_k32.GlobalAlloc.restype = wintypes.HGLOBAL
_k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_k32.GlobalLock.restype = ctypes.c_void_p
_k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]


def _open_clipboard() -> bool:
    for _ in range(25):
        if _u32.OpenClipboard(None):
            return True
        time.sleep(0.04)
    return False


def clipboard_sequence() -> int:
    return int(_u32.GetClipboardSequenceNumber())


def set_clipboard(text: str) -> bool:
    data = text.encode("utf-16-le") + b"\x00\x00"
    with _clip_lock:
        if not _open_clipboard():
            return False
        try:
            _u32.EmptyClipboard()
            handle = _k32.GlobalAlloc(0x0002, len(data))
            ptr = _k32.GlobalLock(handle)
            ctypes.memmove(ptr, data, len(data))
            _k32.GlobalUnlock(handle)
            return bool(_u32.SetClipboardData(CF_UNICODETEXT, handle))
        finally:
            _u32.CloseClipboard()


def get_clipboard() -> str | None:
    """Texto del portapapeles, o None si lo que hay no es texto."""
    with _clip_lock:
        if not _u32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return None
        if not _open_clipboard():
            return None
        try:
            handle = _u32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return None
            ptr = _k32.GlobalLock(handle)
            try:
                return ctypes.wstring_at(ptr) if ptr else None
            finally:
                _k32.GlobalUnlock(handle)
        finally:
            _u32.CloseClipboard()


class ClipboardWatch:
    """Guarda en memoria (nunca en disco) el último texto copiado en el PC."""

    def __init__(self):
        self.text: str | None = None
        self.changed_at = 0.0
        self.origin = "pc"
        self.seq = clipboard_sequence()
        self.lock = threading.Lock()
        self._read_now()

    def _read_now(self) -> None:
        text = get_clipboard()
        if text and text.strip():
            self.text, self.changed_at, self.origin = text[:200_000], time.time(), "pc"

    def _on_change(self) -> None:
        try:
            seq = clipboard_sequence()
            if seq == self.seq:  # lo acabamos de escribir nosotros
                return
            self.seq = seq
            with self.lock:
                self._read_now()
        except Exception as e:
            log(f"portapapeles: {e}")

    def listen_forever(self) -> None:
        """Windows nos avisa cuando cambia el portapapeles (WM_CLIPBOARDUPDATE): cero sondeo, cero batería."""
        try:
            self._listen()
        except Exception as e:
            log(f"sin aviso de portapapeles ({e}); compruebo cada 2 s")
            while True:
                time.sleep(2)
                self._on_change()

    def _listen(self) -> None:
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT

        def proc(hwnd, msg, wparam, lparam):
            if msg == 0x031D:  # WM_CLIPBOARDUPDATE
                self._on_change()
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

        self._wndproc = WNDPROC(proc)  # mantener viva la referencia
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._wndproc, hInstance=hinst, lpszClassName="WinosClipboard")
        user32.RegisterClassW(ctypes.byref(wc))
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                           wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        hwnd = user32.CreateWindowExW(0, "WinosClipboard", "Winos", 0, 0, 0, 0, 0,
                                      wintypes.HWND(-3), None, hinst, None)  # HWND_MESSAGE
        if not hwnd or not user32.AddClipboardFormatListener(hwnd):
            raise OSError("AddClipboardFormatListener")
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def set_from_iphone(self, text: str) -> bool:
        with self.lock:
            ok = set_clipboard(text)
            self.seq = clipboard_sequence()
            self.text, self.changed_at, self.origin = text, time.time(), "iphone"
            return ok

    def snapshot(self) -> dict:
        with self.lock:
            return {"text": self.text, "changed_at": self.changed_at, "origin": self.origin}


# --------------------------------------------------------------------------- notificaciones

def register_app_identity(exe: str, icon: Path) -> None:
    """Registra el AUMID (nombre e icono en las notificaciones) y el protocolo winos:."""
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{AUMID}") as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, str(icon))
            winreg.SetValueEx(k, "IconBackgroundColor", 0, winreg.REG_SZ, "FFF5F3EE")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\winos") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:Winos")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\winos\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'{exe} --uri "%1"')
    except OSError as e:
        log(f"no pude registrar la identidad: {e}")
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    except Exception:
        pass


_TOAST_PS = (
    "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
    "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
    "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:WINOS_TOAST);"
    "$t = [Windows.UI.Notifications.ToastNotification]::new($x); $t.Tag = $env:WINOS_TAG;"
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:WINOS_AUMID).Show($t)"
)


def winos_uri(action: str, path: Path | str = "") -> str:
    return f"winos:{action}?path={urllib.parse.quote(str(path))}" if path else f"winos:{action}"


def toast(title: str, body: str = "", launch: str | None = None,
          buttons: list[tuple[str, str]] | None = None, image: Path | None = None,
          tag: str = "winos", silent: bool = False) -> None:
    def esc(s: str) -> str:
        return xml_escape(s, {'"': "&quot;"})

    attr = f' activationType="protocol" launch="{esc(launch)}"' if launch else ""
    hero = f'<image placement="hero" src="{esc(image.as_uri())}"/>' if image else ""
    actions = ""
    if buttons:
        actions = "<actions>" + "".join(
            f'<action content="{esc(lbl)}" activationType="protocol" arguments="{esc(uri)}"/>'
            for lbl, uri in buttons) + "</actions>"
    audio = '<audio silent="true"/>' if silent else ""
    xml = (f'<toast{attr}><visual><binding template="ToastGeneric"><text>{esc(title)}</text>'
           f'<text>{esc(body)}</text>{hero}</binding></visual>{actions}{audio}</toast>')
    env = dict(os.environ, WINOS_TOAST=xml, WINOS_AUMID=AUMID, WINOS_TAG=tag[:16])
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                          "-Command", _TOAST_PS], env=env, creationflags=CREATE_NO_WINDOW,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log(f"notificación fallida: {e}")


class ReceiveNotifier:
    """Agrupa en una notificación los archivos que llegan seguidos."""

    IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}

    def __init__(self, delay: float = 1.8):
        self.delay, self.files, self.device = delay, [], ""
        self.lock = threading.Lock()
        self.timer: threading.Timer | None = None

    def add(self, path: Path, device: str) -> None:
        with self.lock:
            self.files.append(path)
            self.device = device
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(self.delay, self._fire)
            self.timer.daemon = True
            self.timer.start()

    def _fire(self) -> None:
        with self.lock:
            files, self.files, self.timer = self.files, [], None
        if not files:
            return
        from .i18n import t
        who = self.device or "iPhone"
        if len(files) == 1:
            f = files[0]
            img = f if f.suffix.lower() in self.IMAGE_EXT and f.stat().st_size < 3_000_000 else None
            toast(f.name, t("t_from", device=who), launch=winos_uri("open", f), image=img,
                  buttons=[(t("b_open"), winos_uri("open", f)), (t("b_reveal"), winos_uri("reveal", f))])
        else:
            names = ", ".join(f.name for f in files[:3]) + ("…" if len(files) > 3 else "")
            toast(t("t_many", n=len(files), device=who), names, launch=winos_uri("reveal", files[-1]),
                  buttons=[(t("b_folder"), winos_uri("reveal", files[-1]))])


# --------------------------------------------------------------------------- red

VIRTUAL_HINTS = ("vethernet", "virtual", "vmware", "virtualbox", "hyper-v", "wsl", "nord", "vpn",
                 "tap-", "tun", "wireguard", "bluetooth", "loopback", "docker", "zerotier",
                 "tailscale", "hamachi", "openvpn")


def lan_addresses() -> list[dict]:
    """IPv4 del PC, de más a menos probable de ser la red de casa."""
    found: list[tuple[str, str]] = []
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
             "Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias,IPAddress | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=20, creationflags=CREATE_NO_WINDOW,
            encoding="utf-8", errors="replace")
        data = json.loads(out.stdout or "[]")
        found = [(d.get("InterfaceAlias") or "", d.get("IPAddress") or "")
                 for d in (data if isinstance(data, list) else [data])]
    except Exception as e:
        log(f"no pude listar interfaces: {e}")
    if not found:
        try:
            found = [("", i[4][0]) for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        except OSError:
            pass

    def score(alias: str, ip: str) -> int:
        if not ip or ip.startswith(("127.", "169.254.")):
            return -100
        a = alias.lower()
        s = 30 if ip.startswith("192.168.") else 20 if ip.startswith("10.") else \
            10 if re.match(r"172\.(1[6-9]|2\d|3[01])\.", ip) else 0
        if any(h in a for h in VIRTUAL_HINTS):
            s -= 25
        if any(h in a for h in ("wi-fi", "wifi", "wlan", "ethernet")):
            s += 5
        return s

    unique = {ip: alias for alias, ip in found}
    ranked = sorted(({"alias": a, "ip": ip, "score": score(a, ip)} for ip, a in unique.items()),
                    key=lambda d: d["score"], reverse=True)
    return [r for r in ranked if r["score"] > -100]


# --------------------------------------------------------------------------- estado persistente

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Store:
    """Historial, bandeja de salida y dispositivos emparejados."""

    def __init__(self):
        self.lock = threading.RLock()
        self.history: list[dict] = load_json(DATA_DIR / "history.json", [])
        self.outbox: list[dict] = load_json(DATA_DIR / "outbox.json", [])
        self.devices: dict[str, dict] = load_json(DATA_DIR / "devices.json", {})
        self.counter: int = max([h.get("n", 0) for h in self.history] + [0])
        self.version = 0  # sube con cada cambio, para que la ventana sepa cuándo redibujar

    def _touch(self) -> None:
        self.version += 1

    def _save(self, *which: str) -> None:
        self._touch()
        if "history" in which:
            self.history = self.history[:400]
            save_json(DATA_DIR / "history.json", self.history)
        if "outbox" in which:
            save_json(DATA_DIR / "outbox.json", self.outbox)
        if "devices" in which:
            save_json(DATA_DIR / "devices.json", self.devices)

    # ---- registro (ambas direcciones)
    def add_history(self, **entry) -> dict:
        with self.lock:
            self.counter += 1
            entry.update(n=self.counter, time=time.time())
            self.history.insert(0, entry)
            self._save("history")
            return entry

    def history_paths(self) -> set[str]:
        with self.lock:
            return {h["path"] for h in self.history if h.get("path")}

    # ---- bandeja de salida (PC -> iPhone)
    def add_outbox(self, path: Path, temp: bool = False) -> dict:
        item = {"id": uuid.uuid4().hex[:12], "name": path.name, "path": str(path),
                "size": path.stat().st_size, "added": time.time(), "delivered": [], "temp": temp,
                "type": mimetypes.guess_type(path.name)[0] or "application/octet-stream"}
        with self.lock:
            self.outbox.insert(0, item)
            self._save("outbox")
        return item

    def outbox_items(self) -> list[dict]:
        with self.lock:
            alive = [i for i in self.outbox if Path(i["path"]).is_file()]
            if len(alive) != len(self.outbox):
                self.outbox = alive
                self._save("outbox")
            return [dict(i) for i in alive]

    def outbox_get(self, item_id: str) -> dict | None:
        with self.lock:
            return next((dict(i) for i in self.outbox if i["id"] == item_id), None)

    def mark_delivered(self, item_id: str, device_id: str) -> dict | None:
        with self.lock:
            for i in self.outbox:
                if i["id"] == item_id and device_id not in i["delivered"]:
                    i["delivered"].append(device_id)
                    self._save("outbox")
                    return dict(i)
        return None

    def remove_outbox(self, item_id: str | None = None) -> None:
        with self.lock:
            keep, drop = [], []
            for i in self.outbox:
                (drop if item_id is None or i["id"] == item_id else keep).append(i)
            self.outbox = keep
            self._save("outbox")
        for i in drop:
            p = Path(i["path"])
            if i.get("temp") and is_within(p, OUTBOX_DIR):
                p.unlink(missing_ok=True)

    def prune_outbox(self, max_age_days: float = 7) -> None:
        cutoff = time.time() - max_age_days * 86400
        for i in self.outbox_items():
            if i["added"] < cutoff:
                self.remove_outbox(i["id"])

    # ---- dispositivos
    def add_device(self, device_id: str, name: str, model: str) -> str:
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.devices[device_id] = {"name": name[:60], "model": model[:40], "token": _hash_token(token),
                                       "paired_at": time.time(), "last_seen": time.time()}
            self._save("devices")
        return token

    def device_for_token(self, token: str) -> tuple[str, dict] | None:
        if not token:
            return None
        h = _hash_token(token)
        with self.lock:
            for dev_id, dev in self.devices.items():
                if secrets.compare_digest(dev["token"], h):
                    return dev_id, dev
        return None

    def seen(self, device_id: str) -> None:
        with self.lock:
            dev = self.devices.get(device_id)
            if dev:
                was_recent = time.time() - dev.get("last_seen", 0) < 45
                dev["last_seen"] = time.time()
                if not was_recent:
                    self._save("devices")

    def remove_device(self, device_id: str) -> None:
        with self.lock:
            if self.devices.pop(device_id, None) is not None:
                self._save("devices")


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return f"{n:.1f} GB"
