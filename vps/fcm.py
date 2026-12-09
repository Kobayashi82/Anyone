"""Avisos a la app de Android (net.kobayashi82.anyone) por Firebase Cloud Messaging, API HTTP v1.

El proyecto de Firebase es el de K-Mail (`kobanet-correo`). La clave de su cuenta de servicio está en ANYONE_FCM
(/etc/anyone/fcm.json, del usuario anyone; la instala vps/instalar.sh desde /etc/projectai/fcm.json). Sin ella no
hay avisos por FCM y lo demás sigue igual. El JWT se firma con RS256 (cryptography, ya lo usa webpush.py).

Los mensajes son SOLO DE DATOS y de prioridad alta: así, aunque la app esté cerrada, Android despierta su
servicio (AvisosService.java), que pinta el aviso y confirma la entrega con POST api/push/recibido {id}. Con un
mensaje «notification» lo pintaría Android sin ejecutar nada de la app y no sabríamos si llegó (para los retos,
el plazo cuenta desde la entrega).
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TTL = 24 * 3600
_acceso = {"clave": None, "token": None, "hasta": 0.0}
_cerrojo = threading.Lock()


class ErrorFCM(Exception):
    pass


class Caducado(Exception):
    """Firebase dice que ese token ya no vale (app desinstalada, datos borrados…): hay que olvidarlo."""


def ruta_clave() -> str:
    return os.environ.get("ANYONE_FCM", "/etc/anyone/fcm.json")


def disponible() -> bool:
    return os.path.exists(ruta_clave())


def _b64(datos: bytes) -> bytes:
    return base64.urlsafe_b64encode(datos).rstrip(b"=")


def _token_acceso() -> str:
    """Un token OAuth para FCM; se reutiliza hasta 5 minutos antes de caducar."""
    with _cerrojo:
        if _acceso["token"] and time.time() < _acceso["hasta"]:
            return _acceso["token"]
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        with open(ruta_clave(), encoding="utf-8") as f:
            clave = json.load(f)
        ahora = int(time.time())
        cabecera = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        datos = _b64(json.dumps({"iss": clave["client_email"], "scope": SCOPE, "aud": clave["token_uri"],
                                 "iat": ahora, "exp": ahora + 3600}).encode())
        privada = serialization.load_pem_private_key(clave["private_key"].encode(), password=None)
        firma = _b64(privada.sign(cabecera + b"." + datos, padding.PKCS1v15(), hashes.SHA256()))
        cuerpo = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                         "assertion": (cabecera + b"." + datos + b"." + firma).decode()}).encode()
        with urllib.request.urlopen(urllib.request.Request(clave["token_uri"], data=cuerpo), timeout=20) as r:
            got = json.load(r)
        _acceso.update(clave=clave, token=got["access_token"],
                       hasta=time.time() + int(got.get("expires_in", 3600)) - 300)
        return _acceso["token"]


def enviar(token_fcm: str, datos: dict, colapso: str | None = None) -> None:
    """Un mensaje de datos a un dispositivo. Caducado si el token ya no vale; ErrorFCM con otros fallos."""
    try:
        acceso = _token_acceso()
    except Exception as e:  # noqa: BLE001 — sin red, clave mala…
        raise ErrorFCM(f"sin token de acceso de Firebase: {e}") from e
    android = {"priority": "high", "ttl": f"{TTL}s"}
    if colapso:
        android["collapse_key"] = colapso
    mensaje = {"message": {"token": token_fcm, "data": {k: str(v) for k, v in datos.items()}, "android": android}}
    url = f"https://fcm.googleapis.com/v1/projects/{_acceso['clave']['project_id']}/messages:send"
    req = urllib.request.Request(url, data=json.dumps(mensaje).encode(), method="POST", headers={
        "Authorization": f"Bearer {acceso}", "Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=20):
            return
    except urllib.error.HTTPError as e:
        detalle = e.read().decode(errors="replace")[:400]
        if e.code == 404 or "UNREGISTERED" in detalle or (e.code == 400 and "registration token" in detalle):
            raise Caducado(detalle) from e
        raise ErrorFCM(f"HTTP {e.code} {detalle}") from e
    except OSError as e:
        raise ErrorFCM(str(e)) from e
