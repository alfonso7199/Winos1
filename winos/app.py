"""Arranque de Winos: servidor, Bonjour, portapapeles, icono de bandeja y ventana."""
from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .core import (APP_NAME, ASSETS_DIR, AUMID, DATA_DIR, FROZEN, SERVICE_TYPE, ClipboardWatch, Config,
                   Store, is_within, lan_addresses, log, open_safely, register_app_identity, toast)
from .i18n import t
from .security import Pairing, ensure_certificate, server_context
from .server import Context, Handler, WinosServer, notify_ready, queue_paths

WIN_W, WIN_H = 404, 688
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


# --------------------------------------------------------------------------- utilidades

def launch_command() -> list[str]:
    """Cómo se vuelve a lanzar Winos (para el arranque con Windows y el protocolo winos:)."""
    if FROZEN:
        return [sys.executable]
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return [str(pyw if pyw.exists() else Path(sys.executable)), str(Path(__file__).resolve().parent.parent / "Winos.pyw")]


def quoted(cmd: list[str]) -> str:
    return " ".join(f'"{c}"' for c in cmd)


def get_autostart() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, quoted(launch_command()) + " --background")
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


def local_call(port: int, path: str, data: dict | None = None, timeout: float = 2.0) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"X-Winos-Pc": "1", "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def running_instance(port: int) -> bool:
    try:
        r = local_call(port, "/api/pc/ping", timeout=0.8)
        return r.get("app") == APP_NAME and r.get("v") == 2
    except Exception:
        return False


def retire_v1() -> None:
    """Apaga y desinstala la primera versión (script de Python) si sigue por ahí. Solo en la versión instalada."""
    try:
        r = local_call(7979, "/api/pc/ping", timeout=0.8)
        if r.get("app") == APP_NAME and "v" not in r:
            local_call(7979, "/api/pc/quit", {})
            log("Winos 1 detenido")
            time.sleep(1.5)
    except Exception:
        pass
    folders = {"Startup": "Winos.lnk", "SendTo": "iPhone (Winos).lnk", "Desktop": "Winos.lnk", "Programs": "Winos.lnk"}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for folder, name in folders.items():
                key = {"Startup": "Startup", "SendTo": "SendTo", "Desktop": "Desktop", "Programs": "Programs"}[folder]
                path = Path(os.path.expandvars(winreg.QueryValueEx(k, key)[0])) / name
                if path.exists() and b"winos.py" in path.read_bytes().lower():
                    path.unlink()
                    log(f"quitado acceso directo antiguo {path}")
    except OSError:
        pass


def handle_uri(cfg: Config, uri: str) -> None:
    """winos:open?path=…, winos:reveal?path=… (clic en una notificación)."""
    parsed = urllib.parse.urlsplit(uri)
    action = (parsed.path or "").strip("/")
    target = Path((urllib.parse.parse_qs(parsed.query).get("path") or [""])[0])
    save_dir = Path(cfg["save_dir"])
    if action in ("open", "reveal") and target.exists() and is_within(target, save_dir):
        open_safely(target, reveal=action == "reveal")
    elif save_dir.exists():
        os.startfile(save_dir)


# --------------------------------------------------------------------------- Bonjour

class Bonjour:
    """Anuncia el PC como _winos._tcp con su identificador fijo: el iPhone lo encuentra aunque cambie la IP."""

    def __init__(self, cfg: Config, network: dict):
        self.cfg, self.network = cfg, network
        self.zc = None
        self.ips: list[str] = []

    def update(self) -> None:
        ips = [a["ip"] for a in lan_addresses() if a["score"] > 0][:3]
        self.network["ips"] = ips
        if ips == self.ips and self.zc:
            return
        self.stop()
        self.ips = ips
        if not ips:
            self.network["mdns"] = False
            return
        try:
            from zeroconf import IPVersion, ServiceInfo, Zeroconf
            pc_id = self.cfg["pc_id"]
            host = f"winos-{pc_id[:8]}.local."
            info = ServiceInfo(
                SERVICE_TYPE, f"{self.cfg['pc_name']}.{SERVICE_TYPE}",
                addresses=[socket.inet_aton(ip) for ip in ips], port=self.cfg["port"],
                properties={"id": pc_id, "v": "2", "name": self.cfg["pc_name"]}, server=host)
            zc = Zeroconf(interfaces=ips, ip_version=IPVersion.V4Only)
            zc.register_service(info, allow_name_change=True)
            self.zc = zc
            self.network.update(mdns=True, host=host.rstrip("."))
            log(f"Bonjour: {info.name} en {', '.join(ips)}:{self.cfg['port']}")
        except Exception as e:
            self.network["mdns"] = False
            log(f"Bonjour no disponible: {e}")

    def stop(self) -> None:
        if self.zc:
            try:
                self.zc.unregister_all_services()
                self.zc.close()
            except Exception:
                pass
            self.zc = None

    def watch(self) -> None:
        """Solo revisa la red cuando Windows avisa de que ha cambiado una dirección IP."""
        notify = None
        try:
            notify = ctypes.windll.iphlpapi.NotifyAddrChange
            notify.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        except Exception:
            pass
        while True:
            try:
                self.update()
            except Exception as e:
                log(f"red: {e}")
            if notify:
                notify(None, None)  # bloquea, sin gastar CPU, hasta que cambie la red
                time.sleep(3)       # deja que la red se asiente
            else:
                time.sleep(120)


# --------------------------------------------------------------------------- ventana

def round_corners(hwnd: int) -> None:
    try:
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass


def flyout_position() -> tuple[int, int] | None:
    """Esquina inferior derecha, encima de la barra de tareas (en píxeles lógicos)."""
    try:
        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
        rc = RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rc), 0)  # SPI_GETWORKAREA
        scale = ctypes.windll.user32.GetDpiForSystem() / 96
        return int(rc.r / scale - WIN_W - 14), int(rc.b / scale - WIN_H - 14)
    except Exception:
        return None


class Api:
    """Funciones que la ventana puede llamar con window.pywebview.api.*"""

    def __init__(self, app: "WinosApp"):
        self._app = app

    def hide(self):
        self._app.hide_window()

    def minimize(self):
        if self._app.window:
            self._app.window.minimize()

    def pick_files(self):
        return self._app.pick_and_send()


class WinosApp:
    def __init__(self, cfg: Config, background: bool, send_paths: list[str]):
        self.cfg = cfg
        self.background = background
        self.send_paths = send_paths
        self.window = None
        self.tray = None
        self.server: WinosServer | None = None
        self.quitting = False
        self.window_shown_once = False

    # ------------------------------------------------------------ arranque
    def run(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        Path(self.cfg["save_dir"]).mkdir(parents=True, exist_ok=True)
        if FROZEN and not os.environ.get("WINOS_NO_MIGRATE"):
            retire_v1()
        register_app_identity(quoted(launch_command()), ASSETS_DIR / "winos.png")
        store = Store()
        store.prune_outbox()
        clip = ClipboardWatch()
        cert, key, fingerprint = ensure_certificate()
        network: dict = {"ips": [], "mdns": None, "host": ""}
        pairing = Pairing(store, self.cfg, fingerprint, network, on_paired=self.on_paired)
        self.ctx = Context(cfg=self.cfg, store=store, pairing=pairing, clip=clip, fingerprint=fingerprint,
                           network=network, show_window=self.show_window, quit_app=self.quit,
                           choose_folder=self.choose_folder, get_autostart=get_autostart,
                           set_autostart=set_autostart,
                           on_settings=lambda: threading.Thread(target=self.restart_bonjour, daemon=True).start())
        # red: solo TLS, para el iPhone · local: 127.0.0.1 sin cifrar, solo para la ventana de este PC
        self.server = self.bind("0.0.0.0", "port", range(7979, 8000))
        self.server.ssl_ctx = server_context(cert, key)
        self.local = self.bind("127.0.0.1", "ui_port", range(7960, 7979))
        self.local.local_ui = True
        for srv in (self.server, self.local):
            srv.ctx = self.ctx
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 5}, daemon=True).start()
        self.bonjour = Bonjour(self.cfg, self.ctx.network)
        threading.Thread(target=clip.listen_forever, daemon=True).start()
        threading.Thread(target=self.bonjour.watch, daemon=True).start()
        log(f"Winos {self.cfg['pc_name']}: TLS en el puerto {self.cfg['port']}, ventana en 127.0.0.1:{self.cfg['ui_port']}")
        if self.send_paths:
            items = queue_paths(self.ctx, self.send_paths)
            if items:
                notify_ready(items)
        self.start_tray()
        self.start_window()

    def bind(self, host: str, key: str, fallback: range) -> WinosServer:
        ports = [self.cfg[key]] + [p for p in fallback if p != self.cfg[key]]
        last = None
        for port in ports:
            try:
                srv = WinosServer((host, port), Handler)
                if port != self.cfg[key]:
                    self.cfg.update(**{key: port})
                return srv
            except OSError as e:
                last = e
        raise RuntimeError(f"No hay ningún puerto libre: {last}")

    def restart_bonjour(self) -> None:
        self.bonjour.stop()
        self.bonjour.ips = []
        self.bonjour.update()

    # ------------------------------------------------------------ bandeja
    def start_tray(self) -> None:
        import pystray
        from PIL import Image

        def item_clip(_):
            return self.cfg["clipboard_sync"]

        menu = pystray.Menu(
            pystray.MenuItem(t("tray_open"), lambda: self.show_window(), default=True),
            pystray.MenuItem(t("tray_send"), lambda: threading.Thread(
                target=self.pick_and_send, daemon=True).start()),
            pystray.MenuItem(t("tray_pair"), lambda: self.start_pairing()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(t("tray_clip"), lambda: self.toggle_clip(), checked=item_clip),
            pystray.MenuItem(t("tray_autostart"), lambda: set_autostart(not get_autostart()),
                             checked=lambda _: get_autostart()),
            pystray.MenuItem(t("tray_folder"), lambda: os.startfile(self.cfg["save_dir"])),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(t("tray_quit"), lambda: self.quit()),
        )
        self.tray = pystray.Icon(APP_NAME, Image.open(ASSETS_DIR / "tray.png"), "Winos", menu)
        self.tray.run_detached()

    def toggle_clip(self) -> None:
        self.cfg.update(clipboard_sync=not self.cfg["clipboard_sync"])
        self.ctx.store._touch()

    # ------------------------------------------------------------ ventana
    def start_window(self) -> None:
        import webview
        pos = flyout_position() or (None, None)
        self.window = webview.create_window(
            APP_NAME, f"http://127.0.0.1:{self.cfg['ui_port']}/app/" + ("#bg" if self.background else ""),
            width=WIN_W, height=WIN_H,
            x=pos[0], y=pos[1], resizable=False, frameless=True, easy_drag=False, hidden=self.background,
            background_color="#E9E6DF", js_api=Api(self), shadow=True)
        self.window.events.closing += self._on_closing
        self.window.events.shown += self._on_shown
        self.window.events.loaded += self._on_loaded
        webview.start(gui="edgechromium", private_mode=True, storage_path=str(DATA_DIR / "webview"))
        self.shutdown()

    def _on_shown(self) -> None:
        try:
            round_corners(int(self.window.native.Handle.ToInt64()))
        except Exception:
            pass

    def _on_loaded(self) -> None:
        if self.background and not self.window_shown_once:
            self._suspend_webview(True)

    def _on_closing(self):
        if self.quitting:
            return True
        self.hide_window()
        return False

    def show_window(self) -> None:
        if not self.window:
            return
        self.window_shown_once = True
        pos = flyout_position()
        if pos:
            self.window.move(*pos)
        self._suspend_webview(False)
        self.window.show()
        self.window.restore()
        try:
            self.window.evaluate_js("window.winosResume && winosResume()")
        except Exception:
            pass
        try:
            hwnd = int(self.window.native.Handle.ToInt64())
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            round_corners(hwnd)
        except Exception:
            pass

    def hide_window(self) -> None:
        if self.window:
            try:
                self.window.evaluate_js("window.winosPause && winosPause()")
            except Exception:
                pass
            self.window.hide()
            self._suspend_webview(True)

    def _suspend_webview(self, suspend: bool) -> None:
        """Congela WebView2 mientras la ventana está oculta (como Edge con las pestañas dormidas): 0 % de CPU."""
        try:
            from System import Action  # pythonnet
            form = self.window.native
            wv = form.browser.webview

            def run():
                core = wv.CoreWebView2
                if core is None:
                    return
                if suspend:
                    wv.Visible = False
                    core.TrySuspendAsync()
                else:
                    if core.IsSuspended:
                        core.Resume()
                    wv.Visible = True

            form.Invoke(Action(run))
        except Exception as e:
            log(f"webview {'suspender' if suspend else 'reanudar'}: {e}")

    def pick_and_send(self) -> int:
        import webview
        if not self.window:
            return 0
        paths = self.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True) or []
        items = queue_paths(self.ctx, list(paths))
        return len(items)

    def choose_folder(self, initial: str) -> str | None:
        import webview
        if not self.window:
            return None
        res = self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=initial)
        return str(Path(res[0])) if res else None

    def start_pairing(self) -> None:
        self.ctx.pairing.new_invite()
        self.show_window()

    def on_paired(self, name: str) -> None:
        toast(t("t_paired", device=name), t("t_paired_body"), silent=True, tag="pair")

    # ------------------------------------------------------------ salida
    def quit(self) -> None:
        self.quitting = True
        if self.window:
            self.window.destroy()
        else:
            self.shutdown()

    def shutdown(self) -> None:
        log("Winos se cierra")
        try:
            if self.tray:
                self.tray.stop()
        except Exception:
            pass
        try:
            self.bonjour.stop()
        except Exception:
            pass
        for srv in (self.server, getattr(self, "local", None)):
            if srv:
                threading.Thread(target=srv.shutdown, daemon=True).start()
        threading.Timer(1.5, lambda: os._exit(0)).start()


# --------------------------------------------------------------------------- entrada

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cfg = Config()
    send_paths: list[str] = []
    if "--send" in argv:
        send_paths = [str(Path(p).resolve()) for p in argv[argv.index("--send") + 1:] if not p.startswith("--")]
    uri = argv[argv.index("--uri") + 1] if "--uri" in argv and argv.index("--uri") + 1 < len(argv) else None
    background = "--background" in argv

    if uri and not uri.startswith("winos:show"):
        handle_uri(cfg, uri)
        return 0

    if running_instance(cfg["ui_port"]):
        if send_paths:
            local_call(cfg["ui_port"], "/api/pc/send", {"paths": send_paths, "notify": True}, timeout=600)
        elif "--quit" in argv:
            local_call(cfg["ui_port"], "/api/pc/quit", {})
        elif not background:
            local_call(cfg["ui_port"], "/api/pc/show", {})
        return 0
    if "--quit" in argv:
        return 0

    try:
        WinosApp(cfg, background=background or bool(send_paths), send_paths=send_paths).run()
    except Exception as e:
        log(f"error al arrancar: {e!r}")
        toast(t("t_fail"), str(e)[:200])
        return 1
    return 0
