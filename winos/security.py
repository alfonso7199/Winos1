"""Seguridad de Winos: certificado TLS propio, emparejado por QR y límites de intentos."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import secrets
import ssl
import threading
import time
import urllib.parse
from collections import defaultdict, deque
from pathlib import Path

from .core import DATA_DIR, Store, log, toast

TLS_DIR = DATA_DIR / "tls"


# --------------------------------------------------------------------------- certificado

def ensure_certificate() -> tuple[Path, Path, str]:
    """Clave y certificado propios del PC (se crean una vez). Devuelve (cert, clave, huella SHA-256)."""
    cert_path, key_path = TLS_DIR / "winos-cert.pem", TLS_DIR / "winos-key.pem"
    if not (cert_path.exists() and key_path.exists()):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        TLS_DIR.mkdir(parents=True, exist_ok=True)
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Winos")])
        now = dt.datetime.now(dt.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=365 * 30))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .sign(key, hashes.SHA256()))
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        log("certificado TLS creado")
    der = ssl.PEM_cert_to_DER_cert(cert_path.read_text("ascii"))
    return cert_path, key_path, hashlib.sha256(der).hexdigest()


def server_context(cert: Path, key: Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)
    return ctx


# --------------------------------------------------------------------------- límites

class RateLimiter:
    """Cuenta fallos por clave (IP) en una ventana de tiempo y bloquea temporalmente."""

    def __init__(self, max_fails: int, window: float, block: float):
        self.max_fails, self.window, self.block = max_fails, window, block
        self.fails: dict[str, deque] = defaultdict(deque)
        self.blocked_until: dict[str, float] = {}
        self.lock = threading.Lock()

    def retry_after(self, key: str) -> int:
        with self.lock:
            until = self.blocked_until.get(key, 0)
            if until <= time.time():
                self.blocked_until.pop(key, None)
                return 0
            return int(until - time.time()) + 1

    def fail(self, key: str) -> bool:
        """Apunta un fallo. Devuelve True si con este fallo queda bloqueado."""
        now = time.time()
        with self.lock:
            q = self.fails[key]
            q.append(now)
            while q and q[0] < now - self.window:
                q.popleft()
            if len(q) >= self.max_fails:
                q.clear()
                self.blocked_until[key] = now + self.block
                return True
            return False


# --------------------------------------------------------------------------- emparejado por QR

class Pairing:
    """El PC muestra un QR con su huella TLS y un secreto de un solo uso; el iPhone lo escanea.
    Sin QR activo en la pantalla del PC no se puede emparejar nada."""

    TTL = 300
    MAX_FAILS_PER_INVITE = 5

    def __init__(self, store: Store, cfg, fingerprint: str, network: dict, on_paired=None):
        self.store, self.cfg, self.fingerprint, self.network = store, cfg, fingerprint, network
        self.on_paired = on_paired
        self.invite: dict | None = None
        self.lock = threading.Lock()
        self.per_ip = RateLimiter(max_fails=5, window=600, block=900)
        self.global_ = RateLimiter(max_fails=20, window=600, block=900)

    def new_invite(self) -> dict:
        with self.lock:
            self.invite = {"secret": secrets.token_urlsafe(24), "expires": time.time() + self.TTL, "fails": 0}
        self.store._touch()
        return self.invite

    def cancel(self) -> None:
        with self.lock:
            self.invite = None
        self.store._touch()

    def active(self) -> dict | None:
        with self.lock:
            if self.invite and self.invite["expires"] < time.time():
                self.invite = None
            return dict(self.invite) if self.invite else None

    def qr_payload(self) -> str | None:
        inv = self.active()
        if not inv:
            return None
        q = urllib.parse.urlencode({
            "v": "2", "id": self.cfg["pc_id"], "n": self.cfg["pc_name"], "fp": self.fingerprint,
            "s": inv["secret"], "h": ",".join(self.network.get("ips") or []), "p": str(self.cfg["port"]),
        })
        return f"winos://pair?{q}"

    def claim(self, secret: str, device_id: str, name: str, model: str, ip: str) -> tuple[str | None, str, int]:
        """Devuelve (token, código_de_error, segundos_de_espera)."""
        wait = max(self.per_ip.retry_after(ip), self.global_.retry_after("all"))
        if wait:
            return None, "blocked", wait
        with self.lock:
            inv = self.invite if self.invite and self.invite["expires"] >= time.time() else None
            ok = bool(inv) and secrets.compare_digest(secret.encode(), inv["secret"].encode())
            if ok:
                self.invite = None
            elif inv:
                inv["fails"] += 1
                if inv["fails"] >= self.MAX_FAILS_PER_INVITE:
                    self.invite = None  # el QR deja de valer: hay que generar otro
        if not ok:
            self.per_ip.fail(ip)
            if self.global_.fail("all"):
                self._warn_blocked()
            log(f"emparejado rechazado desde {ip}")
            self.store._touch()
            return None, "invalid" if inv else "expired", 0
        if not re.fullmatch(r"[A-Za-z0-9-]{8,80}", device_id):
            return None, "invalid", 0
        token = self.store.add_device(device_id, name or "iPhone", model)
        log(f"emparejado con {name} ({ip})")
        if self.on_paired:
            self.on_paired(name or "iPhone")
        return token, "", 0

    def _warn_blocked(self) -> None:
        from .i18n import t
        toast(t("t_blocked"), t("t_blocked_body"), tag="block")
