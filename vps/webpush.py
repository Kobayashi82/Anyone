"""Web Push sin dependencias aparte de `cryptography` (en Alpine, py3-cryptography): cifrado aes128gcm (RFC 8291)
y firma VAPID (RFC 8292). Así llegan avisos al móvil con la web instalada como PWA, sin app.

Las claves VAPID se crean la primera vez y se guardan en la tabla `ajustes` de la base de datos.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# A quién avisar si algo va mal con los envíos (la especificación pide un mailto: o una URL)
CONTACTO = "https://anyone.kobayashi82.net/"
TTL = 24 * 3600


class Caducada(Exception):
    """El servicio de push dice que la suscripción ya no existe (404/410): hay que borrarla."""


def b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def deb64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _publica(clave: ec.EllipticCurvePrivateKey) -> bytes:
    return clave.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _hkdf(sal: bytes, ikm: bytes, info: bytes, largo: int) -> bytes:
    return HKDF(hashes.SHA256(), largo, sal, info).derive(ikm)


class Vapid:
    def __init__(self, pem: bytes | None = None):
        self.clave = (serialization.load_pem_private_key(pem, None) if pem
                      else ec.generate_private_key(ec.SECP256R1()))

    def pem(self) -> bytes:
        return self.clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption())

    @property
    def publica(self) -> str:
        """Para la página (applicationServerKey)."""
        return b64(_publica(self.clave))

    def cabecera(self, endpoint: str) -> str:
        u = urllib.parse.urlsplit(endpoint)
        cab = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
        datos = b64(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
                                "sub": CONTACTO}).encode())
        r, s = decode_dss_signature(self.clave.sign(f"{cab}.{datos}".encode(), ec.ECDSA(hashes.SHA256())))
        firma = b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        return f"vapid t={cab}.{datos}.{firma}, k={self.publica}"


def cifrar(p256dh: str, auth: str, contenido: bytes, *, sal: bytes | None = None,
           efimera: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """aes128gcm de RFC 8291 (un solo registro). sal y efimera solo para las pruebas."""
    publica_ua = deb64(p256dh)
    sal = sal or os.urandom(16)
    efimera = efimera or ec.generate_private_key(ec.SECP256R1())
    publica_as = _publica(efimera)
    compartido = efimera.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), publica_ua))
    ikm = _hkdf(deb64(auth), compartido, b"WebPush: info\x00" + publica_ua + publica_as, 32)
    cek = _hkdf(sal, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(sal, ikm, b"Content-Encoding: nonce\x00", 12)
    cifrado = AESGCM(cek).encrypt(nonce, contenido + b"\x02", None)
    return sal + (4096).to_bytes(4, "big") + bytes([len(publica_as)]) + publica_as + cifrado


def enviar(vapid: Vapid, suscripcion: dict, datos: dict, *, urgente: bool = True, tema: str | None = None) -> int:
    """suscripcion: {endpoint, p256dh, auth}. Devuelve el código HTTP; lanza Caducada si ya no vale."""
    cuerpo = cifrar(suscripcion["p256dh"], suscripcion["auth"], json.dumps(datos, ensure_ascii=False).encode())
    cabeceras = {"Authorization": vapid.cabecera(suscripcion["endpoint"]), "Content-Encoding": "aes128gcm",
                 "Content-Type": "application/octet-stream", "TTL": str(TTL),
                 "Urgency": "high" if urgente else "normal"}
    if tema:  # un aviso nuevo del mismo tema sustituye al que aún no se entregó
        cabeceras["Topic"] = tema
    req = urllib.request.Request(suscripcion["endpoint"], cuerpo, method="POST", headers=cabeceras)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            raise Caducada(str(e.code)) from None
        raise
