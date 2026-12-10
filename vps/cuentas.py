"""Cuentas propias de Anyone: usuario y contraseña, sesiones e invitaciones.

- Contraseñas con scrypt (hashlib, sin dependencias): «scrypt$n$r$p$sal$hash» en usuarios.clave_hash.
- Sesión: una clave al azar en una cookie HttpOnly (la APK la usa igual dentro de su WebView, o en la cabecera
  Authorization: Bearer). En la base de datos solo se guarda su SHA-256.
- Invitaciones: las crea el administrador; un solo uso, caducan a los INVITACION_DIAS días.
- Intentos fallidos: como mucho INTENTOS_MAX por IP y por nombre en INTENTOS_VENTANA segundos.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import time

from vps.db import DB

COOKIE = "anyone_sesion"
SESION_DIAS = 365
INVITACION_DIAS = 7
CLAVE_MIN, CLAVE_MAX = 8, 200
NOMBRE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,23}$")
INTENTOS_MAX = 5
INTENTOS_VENTANA = 15 * 60
PARTIDAS_ACTIVAS_MAX = 2  # por persona invitada (el administrador, sin límite)
_N, _R, _P = 2 ** 14, 8, 1


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _deb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(clave.encode(), salt=sal, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${_b64(sal)}${_b64(h)}"


def comprobar_clave(clave: str, guardado: str | None) -> bool:
    if not guardado:
        return False
    try:
        _, n, r, p, sal, h = guardado.split("$")
        otro = hashlib.scrypt(clave.encode(), salt=_deb64(sal), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(otro, _deb64(h))


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validar_nombre(nombre: str) -> str | None:
    """None si vale; si no, por qué."""
    if not NOMBRE.match(nombre):
        return "nombre: de 3 a 24 letras, números, «.», «_» o «-»"
    return None


def validar_clave(clave: str) -> str | None:
    if not (CLAVE_MIN <= len(clave) <= CLAVE_MAX):
        return f"contraseña: al menos {CLAVE_MIN} caracteres"
    return None


# --- sesiones --------------------------------------------------------------------------------------------------

def nueva_sesion(db: DB, usuario_id: int, dispositivo: str = "", ahora: float | None = None) -> str:
    ahora = ahora or time.time()
    token = secrets.token_urlsafe(32)
    db.x("INSERT INTO sesiones (huella, usuario_id, dispositivo, creada, usada) VALUES (?, ?, ?, ?, ?)",
         _huella(token), usuario_id, dispositivo[:200], ahora, ahora)
    return token


def usuario_de_sesion(db: DB, token: str | None, ahora: float | None = None):
    if not token:
        return None
    ahora = ahora or time.time()
    s = db.uno("SELECT * FROM sesiones WHERE huella = ?", _huella(token))
    if s is None or s["usada"] < ahora - SESION_DIAS * 86400:
        return None
    if s["usada"] < ahora - 3600:  # se renueva (como mucho una escritura por hora)
        db.x("UPDATE sesiones SET usada = ? WHERE id = ?", ahora, s["id"])
    return db.uno("SELECT * FROM usuarios WHERE id = ? AND bloqueado = 0", s["usuario_id"])


def cerrar_sesion(db: DB, token: str | None):
    if token:
        db.x("DELETE FROM sesiones WHERE huella = ?", _huella(token))


def entrar(db: DB, nombre: str, clave: str):
    """El usuario si nombre (sin distinguir mayúsculas) y contraseña cuadran; si no, None."""
    u = db.uno("SELECT * FROM usuarios WHERE nombre = ? COLLATE NOCASE", nombre)
    if u is None:
        comprobar_clave(clave, hash_clave("x"))  # mismo tiempo exista o no (no se adivinan nombres)
        return None
    return u if comprobar_clave(clave, u["clave_hash"]) and not u["bloqueado"] else None


def quitar_acceso(db: DB, uid: int):
    """Sin acceso (lo hace el administrador; se puede devolver): fuera sus sesiones y sus avisos. Sus partidas se
    quedan, pero las que estaban en marcha se pausan: nadie las va a leer y no deben gastar el PC."""
    with db.cerrojo:
        db.x("UPDATE usuarios SET bloqueado = 1 WHERE id = ?", uid)
        for tabla in ("sesiones", "dispositivos", "suscripciones"):
            db.x(f"DELETE FROM {tabla} WHERE usuario_id = ?", uid)
        db.x("UPDATE eventos SET estado = 'pausado' WHERE estado = 'pendiente' AND partida_id IN "
             "(SELECT id FROM partidas WHERE usuario_id = ?)", uid)


def devolver_acceso(db: DB, uid: int, ahora: float | None = None):
    """Puede volver a entrar; lo pausado sigue desde ahora (lo que tocaba mientras tanto, enseguida)."""
    ahora = ahora or time.time()
    with db.cerrojo:
        db.x("UPDATE usuarios SET bloqueado = 0 WHERE id = ?", uid)
        db.x("UPDATE eventos SET estado = 'pendiente', wake_at = MAX(wake_at, ?) WHERE estado = 'pausado' AND "
             "partida_id IN (SELECT id FROM partidas WHERE usuario_id = ?)", ahora, uid)


def cambiar_nombre(db: DB, usuario_id: int, nombre: str) -> str | None:
    """None si se cambió; si no, por qué. Se puede cambiar solo mayúsculas/minúsculas del propio nombre."""
    error = validar_nombre(nombre)
    if error:
        return error
    with db.cerrojo:
        if db.uno("SELECT 1 FROM usuarios WHERE nombre = ? COLLATE NOCASE AND id != ?", nombre, usuario_id):
            return "nombre: ya está cogido"
        db.x("UPDATE usuarios SET nombre = ? WHERE id = ?", nombre, usuario_id)
    return None


def poner_clave(db: DB, usuario_id: int, clave: str):
    db.x("UPDATE usuarios SET clave_hash = ? WHERE id = ?", hash_clave(clave), usuario_id)


# --- invitaciones ----------------------------------------------------------------------------------------------

def nueva_invitacion(db: DB, de: int, ahora: float | None = None) -> str:
    ahora = ahora or time.time()
    codigo = secrets.token_urlsafe(12)
    db.x("INSERT INTO invitaciones (codigo, de_usuario_id, creada, caduca) VALUES (?, ?, ?, ?)",
         codigo, de, ahora, ahora + INVITACION_DIAS * 86400)
    return codigo


def invitacion_valida(db: DB, codigo: str, ahora: float | None = None):
    ahora = ahora or time.time()
    return db.uno("SELECT * FROM invitaciones WHERE codigo = ? AND usada_por IS NULL AND caduca > ?",
                  codigo, ahora) if codigo else None


def registrar(db: DB, codigo: str, nombre: str, clave: str, ahora: float | None = None):
    """Crea la cuenta con la invitación (que se gasta). Devuelve (usuario, None) o (None, motivo)."""
    ahora = ahora or time.time()
    for error in (validar_nombre(nombre), validar_clave(clave)):
        if error:
            return None, error
    with db.cerrojo:
        inv = invitacion_valida(db, codigo, ahora)
        if inv is None:
            return None, "invitación: no existe, ya se usó o ha caducado"
        if db.uno("SELECT 1 FROM usuarios WHERE nombre = ? COLLATE NOCASE", nombre):
            return None, "nombre: ya está cogido"
        uid = db.x("INSERT INTO usuarios (nombre, creado, clave_hash, admin) VALUES (?, ?, ?, 0)",
                   nombre, ahora, hash_clave(clave))
        db.x("UPDATE invitaciones SET usada_por = ?, usada_at = ? WHERE id = ?", uid, ahora, inv["id"])
        return db.uno("SELECT * FROM usuarios WHERE id = ?", uid), None


# --- intentos fallidos -----------------------------------------------------------------------------------------

class Freno:
    """Como mucho INTENTOS_MAX fallos por clave (IP, nombre) en INTENTOS_VENTANA segundos."""

    def __init__(self):
        self.fallos: dict[str, list[float]] = {}

    def _recientes(self, clave: str, ahora: float) -> list[float]:
        v = [t for t in self.fallos.get(clave, []) if t > ahora - INTENTOS_VENTANA]
        if v:
            self.fallos[clave] = v
        else:
            self.fallos.pop(clave, None)
        return v

    def bloqueado(self, claves: list[str], ahora: float | None = None) -> bool:
        ahora = ahora or time.time()
        return any(len(self._recientes(c, ahora)) >= INTENTOS_MAX for c in claves)

    def fallo(self, claves: list[str], ahora: float | None = None):
        ahora = ahora or time.time()
        for c in claves:
            self.fallos.setdefault(c, []).append(ahora)
