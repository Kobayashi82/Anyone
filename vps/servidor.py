"""Servidor web del orquestador (aiohttp): la API del juego y la página.

Cuentas propias (vps/cuentas.py): usuario y contraseña, sesión en una cookie (o Authorization: Bearer, para la APK),
invitaciones que crea el administrador. Con ANYONE_AUTHELIA=1 (mientras Authelia siga delante) también vale el
usuario de la cabecera Remote-User; sin Authelia delante NO se puede activar: cualquiera podría mandar esa cabecera.
Las rutas de la página son relativas, así que funciona en un subdominio propio o bajo un prefijo.

Configuración por variables de entorno (en el VPS, /etc/anyone/anyone.conf):
    ANYONE_DB            ruta de la base de datos (data/anyone.db)
    ANYONE_HOST/PUERTO   dónde escucha (127.0.0.1:4040)
    WORKER_URL           el worker del PC (http://10.0.0.2:8097)
    WORKER_CLAVE         su clave
    ANYONE_PREFIJO       ruta bajo la que se publica («/anyone»; vacío en un subdominio propio)
    ANYONE_AUTHELIA      1: fiarse de Remote-User (solo con Authelia delante)
    ANYONE_USUARIO_DEV   solo para probar en local: usuario fijo
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web

from vps import cuentas, juego, webpush
from vps.db import DB
from vps.motor import Motor
from vps.worker_cliente import Worker

WEB = Path(__file__).resolve().parent / "web"
BRIEF_TEXTO_MAX = 300
MENSAJE_MAX = 2000
SSE_LATIDO = 15        # segundos sin nada que decir antes de mandar un comentario (y notar si se cerró)
MARCAS_RECIENTES = 60  # mensajes del jugador cuyas marcas (✓, ✓✓, leído) se mandan en cada actualización
HHMM = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

log = logging.getLogger("servidor")


def _token(req: web.Request) -> str | None:
    a = req.headers.get("Authorization", "")
    return a[7:].strip() if a.startswith("Bearer ") else req.cookies.get(cuentas.COOKIE)


def usuario_o_nada(req: web.Request):
    db: DB = req.app["db"]
    u = cuentas.usuario_de_sesion(db, _token(req))
    if u is not None:
        return u
    nombre = req.headers.get("Remote-User", "").strip() if req.app["authelia"] else ""
    nombre = nombre or os.environ.get("ANYONE_USUARIO_DEV", "")
    if not nombre:
        return None
    u = db.usuario(nombre)
    if not u["admin"] and u["clave_hash"] is None:  # entró por Authelia (o en pruebas): es de casa
        db.x("UPDATE usuarios SET admin = 1 WHERE id = ?", u["id"])
        u = db.usuario(nombre)
    return u


def usuario(req: web.Request):
    u = usuario_o_nada(req)
    if u is None:
        raise web.HTTPUnauthorized(text="Sin sesión")
    return u


def admin(req: web.Request):
    u = usuario(req)
    if not u["admin"]:
        raise web.HTTPForbidden(text="Solo el administrador")
    return u


def partida_del_usuario(req: web.Request) -> dict:
    u = usuario(req)
    try:
        pid = int(req.match_info["id"])
    except ValueError:
        raise web.HTTPNotFound() from None
    p = req.app["db"].partida(pid)
    if p is None or p["usuario_id"] != u["id"]:
        raise web.HTTPNotFound()
    return p


def _resumen(db: DB, p: dict, ahora: float) -> dict:
    ultimo = db.uno("SELECT autor, texto, texto_es, enviado_at FROM mensajes WHERE partida_id = ? AND enviado_at <= ? "
                    "ORDER BY enviado_at DESC, id DESC LIMIT 1", p["id"], ahora)
    e = p["estado_mundo"] or {}
    return {
        "id": p["id"], "titulo": p["titulo"], "estado": p["estado"], "creada": p["creada"],
        "compartir": p.get("compartir"),
        "actualizada": p["actualizada"],
        "personaje": (p["biblia"] or {}).get("personaje", {}).get("nombre", ""),
        "en_comunicador": bool(e.get("en_comunicador")),
        "sin_senal": bool(e.get("sin_senal")),
        "final": (e.get("final") or {}).get("tipo"),
        "escribiendo": escribiendo(db, p["id"], ahora),
        # Algo de esta partida espera al PC (ya ha fallado al menos un intento)
        "esperando_pc": db.uno("SELECT 1 FROM eventos WHERE partida_id = ? AND estado = 'pendiente' "
                               "AND fallo_desde IS NOT NULL", p["id"]) is not None,
        "ultimo": dict(ultimo) if ultimo else None,
    }


def marca(f, ahora: float | None = None) -> str | None:
    """La marca de un mensaje del jugador: enviado (✓), recibido (✓✓), leido (✓✓ en color) o perdido.
    leido_at puede ser futuro (lo está leyendo): con `ahora`, solo cuenta si ya ha pasado."""
    if f["autor"] != "jugador":
        return None
    if f["perdido"]:
        return "perdido"
    if f["leido_at"] and (ahora is None or f["leido_at"] <= ahora):
        return "leido"
    return "recibido" if f["recibido_at"] else "enviado"


def estado_partida(db: DB, p: dict, ahora: float, tras: float = 0) -> dict:
    """Lo que la página necesita de una partida: los mensajes que ya han llegado desde `tras` (la hora de llegada
    del último que tiene), las marcas de los últimos del jugador y el estado del personaje."""
    filas = db.q("SELECT * FROM mensajes WHERE partida_id = ? AND enviado_at >= ? AND enviado_at <= ? "
                 "ORDER BY enviado_at, id", p["id"], tras, ahora)
    # Lo próximo que cambia solo: llega un mensaje del personaje o se pone una marca de leído
    proximo = db.uno("SELECT MIN(t) AS t FROM (SELECT MIN(enviado_at) AS t FROM mensajes WHERE partida_id = ? AND "
                     "enviado_at > ? UNION ALL SELECT MIN(leido_at) FROM mensajes WHERE partida_id = ? AND "
                     "autor = 'jugador' AND leido_at > ?)", p["id"], ahora, p["id"], ahora)
    recientes = db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'jugador' ORDER BY id DESC LIMIT ?",
                     p["id"], MARCAS_RECIENTES)
    r = _resumen(db, p, ahora)
    r["mensajes"] = [{"id": f["id"], "autor": f["autor"], "texto": f["texto"], "texto_es": f["texto_es"],
                      "enviado_at": f["enviado_at"], "marca": marca(f, ahora)} for f in filas]
    r["marcas"] = {str(f["id"]): marca(f, ahora) for f in recientes}
    r["proximo_en"] = round(proximo["t"] - ahora, 2) if proximo and proximo["t"] else None
    r["brief"] = p["brief"]
    canal = (p["biblia"] or {}).get("canal") or {}
    r["canal"] = {"mecanica": juego.mecanica(p["biblia"]), "limite": juego.limite_caracteres(p["biblia"]),
                  "tipo": canal.get("tipo", "")}
    if p["estado"] == "terminada" and p["biblia"]:
        r["historia"] = historia(db, p)
    return r


def historia(db: DB, p: dict) -> dict:
    """Lo que el jugador ve al terminar: la biblia del Director entera, el final, cómo quedó todo y las tiradas."""
    e, m = p["estado_mundo"] or {}, p["memoria"] or {}
    tiradas = db.q("SELECT resultado, COUNT(*) AS n FROM tiradas WHERE partida_id = ? GROUP BY resultado", p["id"])
    siguiente = db.uno("SELECT id FROM partidas WHERE partida_anterior_id = ? ORDER BY id DESC LIMIT 1", p["id"])
    return {
        "biblia": {k: v for k, v in p["biblia"].items() if k != "brief"},
        "final": e.get("final"),
        "dia": e.get("dia_partida"),
        "salud": e.get("salud"),
        "hilos_abiertos": m.get("hilos_abiertos", []),
        "semillas": m.get("semillas", []),
        "hechos": m.get("hechos", []),
        "resumen": m.get("resumen", ""),
        "notas_director": m.get("notas_director", []),
        "tiradas": {f["resultado"]: f["n"] for f in tiradas},
        "anterior": p.get("partida_anterior_id"),
        "siguiente": siguiente["id"] if siguiente else None,
    }


def escribiendo(db: DB, pid: int, ahora: float) -> bool:
    """«Escribiendo…»: hay una respuesta generándose o mensajes del personaje que aún no han llegado. Nunca
    mientras aún está leyendo lo último del jugador (primero sale «leído», luego se pone a escribir)."""
    if db.uno("SELECT 1 FROM mensajes WHERE partida_id = ? AND autor = 'jugador' AND leido_at > ?", pid, ahora):
        return False
    if db.uno("SELECT 1 FROM eventos WHERE partida_id = ? AND tipo IN ('respuesta', 'suceso', 'despertar', 'final') "
              "AND estado = 'haciendo'", pid):
        return True
    return db.uno("SELECT 1 FROM mensajes WHERE partida_id = ? AND autor = 'personaje' AND enviado_at > ?",
                  pid, ahora) is not None


# --- rutas ---------------------------------------------------------------------------------------------------------

async def yo(req):
    u = usuario(req)
    return web.json_response({"nombre": u["nombre"], "idioma_ui": u["idioma_ui"], "admin": bool(u["admin"]),
                              "tiene_clave": u["clave_hash"] is not None,
                              "limite": None if u["admin"] else cuentas.PARTIDAS_ACTIVAS_MAX})


# --- cuentas -------------------------------------------------------------------------------------------------------

def _ip(req: web.Request) -> str:
    # Detrás de Caddy (que pone X-Forwarded-For; solo él llega a 127.0.0.1)
    return req.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or (req.remote or "")


def _con_sesion(req: web.Request, u, cuerpo: dict) -> web.Response:
    token = cuentas.nueva_sesion(req.app["db"], u["id"], req.headers.get("User-Agent", ""))
    r = web.json_response({**cuerpo, "nombre": u["nombre"], "token": token})
    seguro = req.secure or req.headers.get("X-Forwarded-Proto") == "https"
    r.set_cookie(cuentas.COOKIE, token, max_age=cuentas.SESION_DIAS * 86400, httponly=True, secure=seguro,
                 samesite="Lax", path="/")
    return r


async def _datos(req) -> dict:
    try:
        d = await req.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="JSON") from None
    if not isinstance(d, dict):
        raise web.HTTPBadRequest(text="JSON")
    return d


async def entrar(req):
    d = await _datos(req)
    nombre, clave = str(d.get("nombre", "")).strip(), str(d.get("clave", ""))
    freno: cuentas.Freno = req.app["freno"]
    claves = ["ip:" + _ip(req), "nombre:" + nombre.lower()]
    if freno.bloqueado(claves):
        raise web.HTTPTooManyRequests(text="Demasiados intentos: prueba dentro de un rato")
    u = cuentas.entrar(req.app["db"], nombre, clave)
    if u is None:
        freno.fallo(claves)
        raise web.HTTPUnauthorized(text="Usuario o contraseña incorrectos")
    return _con_sesion(req, u, {"ok": True})


async def salir(req):
    cuentas.cerrar_sesion(req.app["db"], _token(req))
    r = web.json_response({"ok": True})
    r.del_cookie(cuentas.COOKIE, path="/")
    return r


async def cambiar_clave(req):
    u = usuario(req)
    d = await _datos(req)
    nueva = str(d.get("nueva", ""))
    if u["clave_hash"] is not None:  # la primera vez (entrando por Authelia) no hay actual que pedir
        freno: cuentas.Freno = req.app["freno"]
        claves = ["ip:" + _ip(req), "nombre:" + u["nombre"].lower()]
        if freno.bloqueado(claves):
            raise web.HTTPTooManyRequests(text="Demasiados intentos: prueba dentro de un rato")
        if not cuentas.comprobar_clave(str(d.get("actual", "")), u["clave_hash"]):
            freno.fallo(claves)
            raise web.HTTPForbidden(text="La contraseña actual no es esa")
    error = cuentas.validar_clave(nueva)
    if error:
        raise web.HTTPBadRequest(text=error)
    cuentas.poner_clave(req.app["db"], u["id"], nueva)
    return web.json_response({"ok": True})


async def cambiar_nombre(req):
    u = usuario(req)
    d = await _datos(req)
    error = cuentas.cambiar_nombre(req.app["db"], u["id"], str(d.get("nombre", "")).strip())
    if error:
        raise web.HTTPBadRequest(text=error)
    return web.json_response({"ok": True})


async def ver_invitacion(req):
    """Pública: ¿vale este código? (la página de registro lo mira antes de pedir los datos)."""
    inv = cuentas.invitacion_valida(req.app["db"], req.match_info["codigo"])
    if inv is None:
        raise web.HTTPNotFound(text="Esta invitación no existe, ya se usó o ha caducado.")
    de = req.app["db"].uno("SELECT nombre FROM usuarios WHERE id = ?", inv["de_usuario_id"])
    return web.json_response({"de": de["nombre"] if de else "", "caduca": inv["caduca"]})


async def registro(req):
    d = await _datos(req)
    freno: cuentas.Freno = req.app["freno"]
    claves = ["ip:" + _ip(req)]
    if freno.bloqueado(claves):
        raise web.HTTPTooManyRequests(text="Demasiados intentos: prueba dentro de un rato")
    u, error = cuentas.registrar(req.app["db"], str(d.get("codigo", "")), str(d.get("nombre", "")).strip(),
                                 str(d.get("clave", "")))
    if u is None:
        if error.startswith("invitación"):
            freno.fallo(claves)
        raise web.HTTPBadRequest(text=error)
    if d.get("idioma_ui") in ("es", "en"):
        req.app["db"].x("UPDATE usuarios SET idioma_ui = ? WHERE id = ?", d["idioma_ui"], u["id"])
    return _con_sesion(req, u, {"ok": True})


async def invitaciones(req):
    admin(req)
    db: DB = req.app["db"]
    ahora = time.time()
    pendientes = db.q("SELECT codigo, creada, caduca FROM invitaciones WHERE usada_por IS NULL AND caduca > ? "
                      "ORDER BY creada DESC", ahora)
    usuarios = db.q("SELECT u.id, u.nombre, u.admin, u.bloqueado, u.creado, (SELECT COUNT(*) FROM partidas p WHERE "
                    "p.usuario_id = u.id) AS partidas, (SELECT COUNT(*) FROM partidas p WHERE p.usuario_id = u.id "
                    "AND p.estado IN ('creando', 'activa')) AS activas FROM usuarios u ORDER BY u.creado")
    return web.json_response({"invitaciones": [dict(f) for f in pendientes],
                              "usuarios": [{**dict(f), "admin": bool(f["admin"]), "bloqueado": bool(f["bloqueado"])}
                                           for f in usuarios]})


def _otro_usuario(req):
    """El administrador gestiona a otra persona (no a sí mismo ni a otro administrador)."""
    yo_ = admin(req)
    try:
        uid = int(req.match_info["uid"])
    except ValueError:
        raise web.HTTPNotFound() from None
    u = req.app["db"].uno("SELECT * FROM usuarios WHERE id = ?", uid)
    if u is None:
        raise web.HTTPNotFound()
    if u["id"] == yo_["id"] or u["admin"]:
        raise web.HTTPForbidden(text="A un administrador no se le gestiona desde aquí")
    return u


async def usuario_nombre(req):
    u = _otro_usuario(req)
    d = await _datos(req)
    error = cuentas.cambiar_nombre(req.app["db"], u["id"], str(d.get("nombre", "")).strip())
    if error:
        raise web.HTTPBadRequest(text=error)
    return web.json_response({"ok": True})


async def usuario_clave(req):
    """Una contraseña nueva para otra persona (la olvidó): sus sesiones se cierran."""
    u = _otro_usuario(req)
    d = await _datos(req)
    nueva = str(d.get("nueva", ""))
    error = cuentas.validar_clave(nueva)
    if error:
        raise web.HTTPBadRequest(text=error)
    cuentas.poner_clave(req.app["db"], u["id"], nueva)
    req.app["db"].x("DELETE FROM sesiones WHERE usuario_id = ?", u["id"])
    return web.json_response({"ok": True})


async def usuario_acceso(req):
    u = _otro_usuario(req)
    d = await _datos(req)
    if d.get("acceso"):
        cuentas.devolver_acceso(req.app["db"], u["id"])
        req.app["motor"].despertar()
    else:
        cuentas.quitar_acceso(req.app["db"], u["id"])
    return web.json_response({"ok": True})


async def usuario_borrar(req):
    u = _otro_usuario(req)
    req.app["db"].borrar_usuario(u["id"])
    return web.json_response({"ok": True})


async def nueva_invitacion(req):
    u = admin(req)
    return web.json_response({"codigo": cuentas.nueva_invitacion(req.app["db"], u["id"])})


async def borrar_invitacion(req):
    admin(req)
    req.app["db"].x("DELETE FROM invitaciones WHERE codigo = ? AND usada_por IS NULL", req.match_info["codigo"])
    return web.json_response({"ok": True})


def _cabe_otra(db: DB, u):
    """Las personas invitadas: como mucho PARTIDAS_ACTIVAS_MAX partidas a la vez (creando o activas)."""
    if u["admin"]:
        return
    n = db.uno("SELECT COUNT(*) AS n FROM partidas WHERE usuario_id = ? AND estado IN ('creando', 'activa')",
               u["id"])["n"]
    if n >= cuentas.PARTIDAS_ACTIVAS_MAX:
        raise web.HTTPConflict(text=f"Ya tienes {n} partidas en marcha: termina o abandona una antes de empezar otra")


async def idioma_ui(req):
    u = usuario(req)
    d = await req.json()
    if d.get("idioma_ui") not in ("es", "en"):
        raise web.HTTPBadRequest(text="idioma")
    req.app["db"].x("UPDATE usuarios SET idioma_ui = ? WHERE id = ?", d["idioma_ui"], u["id"])
    return web.json_response({"ok": True})


async def estado_pc(req):
    usuario(req)
    m: Motor = req.app["motor"]
    return web.json_response({"pc": m.pc, "en_curso": m.en_curso})


async def partidas(req):
    u = usuario(req)
    db: DB = req.app["db"]
    ahora = time.time()
    filas = db.q("SELECT id FROM partidas WHERE usuario_id = ? ORDER BY actualizada DESC", u["id"])
    return web.json_response([_resumen(db, db.partida(f["id"]), ahora) for f in filas])


async def nueva_partida(req):
    u = usuario(req)
    d = await req.json()
    try:
        minimo = int(d.get("duracion_min_dias", 5))
        maximo = int(d.get("duracion_max_dias", 14))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="duración") from None
    if not (1 <= minimo < maximo <= 60):
        raise web.HTTPBadRequest(text="duración")
    _cabe_otra(req.app["db"], u)
    tono = d.get("tono", "balanced")
    if tono not in ("balanced", "more humor", "more drama"):
        raise web.HTTPBadRequest(text="tono")
    velocidad = d.get("velocidad", 1)
    if velocidad not in juego.VELOCIDADES:
        raise web.HTTPBadRequest(text="velocidad")
    brief = {"texto": str(d.get("texto", "")).strip()[:BRIEF_TEXTO_MAX], "tono": tono,
             "puede_morir": bool(d.get("puede_morir", True)), "duracion_min_dias": minimo,
             "duracion_max_dias": maximo, "velocidad": velocidad, "silencio": _silencio(d.get("silencio"))}
    pid = req.app["db"].nueva_partida(u["id"], brief, idioma="en")
    req.app["motor"].despertar()
    return web.json_response({"id": pid})


def _silencio(s) -> dict | None:
    """{desde, hasta, zona} (horas del jugador en su zona horaria) o None si no quiere silencio."""
    if s is None or s is False:
        return None
    if not isinstance(s, dict) or not HHMM.match(str(s.get("desde", ""))) or not HHMM.match(str(s.get("hasta", ""))):
        raise web.HTTPBadRequest(text="silencio")
    try:
        ZoneInfo(str(s.get("zona", "")))
    except (ZoneInfoNotFoundError, ValueError):
        raise web.HTTPBadRequest(text="zona") from None
    return {"desde": s["desde"], "hasta": s["hasta"], "zona": s["zona"]}


def _tras(valor) -> float:
    try:
        return float(valor or 0)
    except ValueError:
        return 0.0


async def ver_partida(req):
    p = partida_del_usuario(req)
    # «tras»: la hora de llegada del último mensaje que ya tiene la página (por hora, no por id: un mensaje del
    # personaje que llega con retraso puede tener un id menor que uno del jugador escrito después)
    return web.json_response(estado_partida(req.app["db"], p, time.time(), _tras(req.query.get("tras"))))


async def eventos_partida(req):
    """SSE: la página abierta recibe los mensajes en cuanto llegan, «escribiendo…», las marcas y el estado.
    La página lo cierra al ocultarse: mientras está abierto, la partida cuenta como «mirada» y no hay Web Push."""
    p = partida_del_usuario(req)
    db: DB = req.app["db"]
    bus = req.app["motor"].bus
    pid = p["id"]
    resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache",
                                       "X-Accel-Buffering": "no"})
    await resp.prepare(req)
    cola = bus.suscribir(pid)
    tras = _tras(req.headers.get("Last-Event-ID") or req.query.get("tras"))
    enviados: set[int] = set()
    ultimo = None
    try:
        while True:
            ahora = time.time()
            actual = db.partida(pid)
            if actual is None:  # borrada
                break
            d = estado_partida(db, actual, ahora, tras)
            d["mensajes"] = [m for m in d["mensajes"] if m["id"] not in enviados]
            d["pc"] = req.app["motor"].pc["estado"]
            clave = json.dumps({k: v for k, v in d.items() if k not in ("mensajes", "proximo_en")}, sort_keys=True)
            if d["mensajes"] or clave != ultimo:
                for m in d["mensajes"]:
                    enviados.add(m["id"])
                    tras = max(tras, m["enviado_at"])
                await resp.write(f"id: {tras}\ndata: {json.dumps(d, ensure_ascii=False)}\n\n".encode())
                ultimo = clave
            espera = SSE_LATIDO if d["proximo_en"] is None else min(SSE_LATIDO, max(0.05, d["proximo_en"]))
            try:
                await asyncio.wait_for(cola.get(), espera)
            except asyncio.TimeoutError:
                if espera == SSE_LATIDO:
                    await resp.write(b": latido\n\n")
    except (ConnectionResetError, ConnectionError):
        pass
    finally:
        bus.baja(pid, cola)
    return resp


async def escribir(req):
    p = partida_del_usuario(req)
    if p["estado"] != "activa":
        raise web.HTTPConflict(text="La partida no está activa")
    d = await req.json()
    texto = str(d.get("texto", "")).strip()
    if not texto or len(texto) > MENSAJE_MAX:
        raise web.HTTPBadRequest(text="texto")
    ids = juego.mensaje_jugador(req.app["db"], p["id"], texto)
    req.app["motor"].despertar()
    req.app["motor"].bus.publicar(p["id"])
    return web.json_response({"ids": ids})


async def terminar(req):
    """Abandonar una partida (el final de verdad lo decide el Director). Después se puede ver la historia."""
    p = partida_del_usuario(req)
    if p["estado"] in ("activa", "creando"):
        juego.terminar(req.app["db"], p["id"], time.time())
    req.app["motor"].bus.publicar(p["id"])
    return web.json_response({"ok": True})


async def borrar(req):
    """Borrar una partida del todo (no se puede deshacer; la página lo confirma antes)."""
    p = partida_del_usuario(req)
    req.app["db"].borrar_partida(p["id"])
    req.app["motor"].bus.publicar(p["id"])
    return web.json_response({"ok": True})


async def compartir(req):
    """Un enlace de solo lectura (…/c/<clave>) que no pasa por Authelia: quien lo tenga ve la conversación (y la
    historia, si ha terminado), sin poder escribir. Siempre la misma clave hasta que se deje de compartir."""
    p = partida_del_usuario(req)
    clave = p.get("compartir")
    if not clave:
        clave = secrets.token_urlsafe(18)
        req.app["db"].x("UPDATE partidas SET compartir = ? WHERE id = ?", clave, p["id"])
    return web.json_response({"clave": clave})


async def dejar_de_compartir(req):
    p = partida_del_usuario(req)
    req.app["db"].x("UPDATE partidas SET compartir = NULL WHERE id = ?", p["id"])
    return web.json_response({"ok": True})


# --- enlaces compartidos (sin Authelia: no se mira Remote-User, solo la clave) ---------------------------------------

def _compartida(req) -> dict:
    p = req.app["db"].partida_compartida(req.match_info["clave"])
    if p is None or p["estado"] in ("creando", "error"):
        raise web.HTTPNotFound(text="Este enlace no existe o ya no se comparte.")
    return p


def publica(d: dict) -> dict:
    """Lo que ve quien tiene el enlace: lo mismo que el jugador, menos lo suyo (su idea de partida, el enlace)."""
    return {k: v for k, v in d.items() if k not in ("brief", "compartir", "esperando_pc")}


async def ver_compartida(req):
    p = _compartida(req)
    html = pagina()
    html = html.replace("<head>", '<head>\n<meta name="robots" content="noindex">\n<script>window.COMPARTIDA = '
                        + json.dumps(req.match_info["clave"]) + "</script>", 1)
    return web.Response(text=html, content_type="text/html",
                        headers={"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"})


async def datos_compartida(req):
    p = _compartida(req)
    return web.json_response(publica(estado_partida(req.app["db"], p, time.time(), _tras(req.query.get("tras")))))


async def continuar(req):
    """Una historia nueva que parte del final de esta (mismo brief; la crea el Director como cualquier otra)."""
    u = usuario(req)
    p = partida_del_usuario(req)
    db: DB = req.app["db"]
    if p["estado"] != "terminada" or not p["biblia"]:
        raise web.HTTPConflict(text="La partida no ha terminado")
    ya = db.uno("SELECT id FROM partidas WHERE partida_anterior_id = ?", p["id"])
    if ya:
        return web.json_response({"id": ya["id"]})
    _cabe_otra(db, u)
    pid = db.nueva_partida(u["id"], p["brief"], idioma=p["idioma"], anterior=p["id"])
    req.app["motor"].despertar()
    return web.json_response({"id": pid})


# --- avisos (Web Push) ---------------------------------------------------------------------------------------------

async def push_estado(req):
    u = usuario(req)
    db: DB = req.app["db"]
    n = db.uno("SELECT COUNT(*) AS n FROM suscripciones WHERE usuario_id = ?", u["id"])["n"]
    m = db.uno("SELECT COUNT(*) AS n FROM dispositivos WHERE usuario_id = ?", u["id"])["n"]
    return web.json_response({"clave": req.app["motor"].vapid.publica, "suscripciones": n, "dispositivos": m})


async def push_suscribir(req):
    u = usuario(req)
    d = await req.json()
    try:
        endpoint, p256dh, auth = str(d["endpoint"]), str(d["keys"]["p256dh"]), str(d["keys"]["auth"])
    except (KeyError, TypeError):
        raise web.HTTPBadRequest(text="suscripción") from None
    if not endpoint.startswith("https://") or len(endpoint) > 1000 or len(webpush.deb64(p256dh)) != 65:
        raise web.HTTPBadRequest(text="suscripción")
    req.app["db"].x("INSERT INTO suscripciones (usuario_id, endpoint, p256dh, auth, creado) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(endpoint) DO UPDATE SET usuario_id = excluded.usuario_id, p256dh = excluded.p256dh, "
                    "auth = excluded.auth", u["id"], endpoint, p256dh, auth, time.time())
    return web.json_response({"ok": True})


async def push_baja(req):
    u = usuario(req)
    d = await req.json()
    req.app["db"].x("DELETE FROM suscripciones WHERE usuario_id = ? AND endpoint = ?", u["id"], str(d.get("endpoint")))
    return web.json_response({"ok": True})


async def push_probar(req):
    u = usuario(req)
    db: DB = req.app["db"]
    vapid = req.app["motor"].vapid
    es = u["idioma_ui"] == "es"
    datos = {"partida": 0, "titulo": "Anyone?", "url": "#/",
             "texto": "Los avisos funcionan." if es else "Notifications work."}

    def enviar() -> int:
        n = 0
        for s in db.q("SELECT * FROM suscripciones WHERE usuario_id = ?", u["id"]):
            try:
                webpush.enviar(vapid, dict(s), datos)
                n += 1
            except webpush.Caducada:
                db.x("DELETE FROM suscripciones WHERE id = ?", s["id"])
            except Exception as e:  # noqa: BLE001
                log.warning("push de prueba: %s", e)
        return n + req.app["motor"].avisar_app(u["id"], datos)
    return web.json_response({"enviados": await asyncio.to_thread(enviar)})


# --- la app de Android (FCM) ---------------------------------------------------------------------------------------

async def dispositivo_alta(req):
    """La app registra su token de FCM (al entrar y cada vez que Firebase lo renueva)."""
    u = usuario(req)
    d = await req.json()
    token = str(d.get("token") or "")
    if not 20 <= len(token) <= 4096:
        raise web.HTTPBadRequest(text="token")
    req.app["db"].x("INSERT INTO dispositivos (usuario_id, token_fcm, creado) VALUES (?, ?, ?) "
                    "ON CONFLICT(token_fcm) DO UPDATE SET usuario_id = excluded.usuario_id", u["id"], token, time.time())
    return web.json_response({"ok": True})


async def dispositivo_baja(req):
    u = usuario(req)
    d = await req.json()
    req.app["db"].x("DELETE FROM dispositivos WHERE usuario_id = ? AND token_fcm = ?", u["id"], str(d.get("token")))
    return web.json_response({"ok": True})


async def push_recibido(req):
    """La app confirma que le ha llegado un aviso (sin sesión: el id de entrega es al azar y de un solo uso)."""
    try:
        entrega = str((await req.json()).get("id") or "")[:64]
    except (ValueError, AttributeError):
        raise web.HTTPBadRequest(text="id") from None
    req.app["db"].x("UPDATE entregas SET recibido = ? WHERE id = ? AND recibido IS NULL", time.time(), entrega)
    return web.json_response({"ok": True})


def _carpeta_app() -> Path:
    return Path(os.environ.get("ANYONE_APP", "/var/lib/anyone/app"))


async def a_la_app(req):
    raise web.HTTPFound("app/")


async def pagina_app(req):
    """La descarga del APK (lo deja ahí app/compilar.ps1 -Publicar, con su version.json)."""
    try:
        info = json.loads((_carpeta_app() / "version.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise web.HTTPNotFound(text="Todavía no hay app publicada") from None
    mb = info.get("size", 0) / 1e6
    html = APP_HTML.replace("{version}", str(info.get("version", "?"))).replace("{mb}", f"{mb:.1f}")
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})


async def version_app(req):
    """Lo que consulta el actualizador de la app: {version, code, size, sha256, date}."""
    v = _carpeta_app() / "version.json"
    if not v.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(v, headers={"Cache-Control": "no-cache", "Content-Type": "application/json"})


async def descargar_app(req):
    apk = _carpeta_app() / "Anyone.apk"
    if not apk.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(apk, headers={"Cache-Control": "no-cache",
                                          "Content-Type": "application/vnd.android.package-archive",
                                          "Content-Disposition": 'attachment; filename="Anyone.apk"'})


APP_HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Anyone? para Android</title><link rel="icon" href="../static/icono.svg">
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#16171a;color:#e8e6e3;
font:16px/1.5 system-ui,sans-serif}main{max-width:26rem;padding:2rem;text-align:center}img{width:96px}
a.b{display:inline-block;margin:1rem 0;padding:.8rem 1.6rem;border-radius:.6rem;background:#f0a83c;color:#16171a;
font-weight:700;text-decoration:none}small{color:#9a9893}ol{text-align:left;color:#c9c6c1}</style></head>
<body><main><img src="../static/icono.svg" alt=""><h1>Anyone? para Android</h1>
<p>Versión {version} · {mb} MB</p><a class="b" href="Anyone.apk">Descargar el APK</a>
<ol><li>Ábrelo en el móvil y permite instalar apps de esa fuente.</li>
<li>Entra con tu usuario y contraseña de siempre.</li>
<li>En «Tu cuenta», activa los avisos.</li>
<li>Xiaomi: inicio automático activado y batería «sin restricciones», o los avisos no llegarán con la app cerrada.</li></ol>
<small>Es la misma web, con avisos que llegan aunque la app esté cerrada.</small></main></body></html>
"""


# --- página --------------------------------------------------------------------------------------------------------

async def inicio(req):
    return web.Response(text=pagina(), content_type="text/html", headers={"Cache-Control": "no-cache"})


def pagina() -> str:
    """index.html con la versión de app.js y app.css en la URL (su fecha): al cambiarlos, la página (y la app de
    Android, que abre esta web) los pide de nuevo aunque tuviera guardados los de antes."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for f in ("app.js", "app.css"):
        html = html.replace(f'"static/{f}"', f'"static/{f}?v={int((WEB / f).stat().st_mtime)}"')
    return html


async def trabajador(req):
    """El service worker va en la raíz de la página (su alcance es la carpeta donde está)."""
    return web.FileResponse(WEB / "sw.js", headers={"Cache-Control": "no-cache",
                                                    "Content-Type": "text/javascript; charset=utf-8"})


async def manifiesto(req):
    return web.FileResponse(WEB / "manifest.webmanifest", headers={"Cache-Control": "no-cache",
                                                                   "Content-Type": "application/manifest+json"})


# --- arranque ------------------------------------------------------------------------------------------------------

def crear_app(db: DB, llms: dict, prefijos: tuple[str, ...] = ("",), authelia: bool = False) -> web.Application:
    """prefijos: rutas bajo las que responde la página («» en un subdominio propio, «/anyone» en el dominio
    principal). Puede haber varias a la vez, para pasar de una a otra sin romper nada.
    authelia: fiarse de la cabecera Remote-User (solo si Authelia va delante)."""
    app = web.Application(client_max_size=64 * 1024)
    app["db"] = db
    app["motor"] = Motor(db, llms)
    app["authelia"] = authelia
    app["freno"] = cuentas.Freno()
    for p in prefijos:
        p = p.rstrip("/")
        app.router.add_get(p + "/", inicio)
        app.router.add_get(p + "/sw.js", trabajador)
        app.router.add_get(p + "/manifest.webmanifest", manifiesto)
        app.router.add_get(p + "/api/yo", yo)
        app.router.add_post(p + "/api/yo/idioma", idioma_ui)
        app.router.add_post(p + "/api/yo/clave", cambiar_clave)
        app.router.add_post(p + "/api/yo/nombre", cambiar_nombre)
        app.router.add_post(p + "/api/entrar", entrar)
        app.router.add_post(p + "/api/salir", salir)
        app.router.add_get(p + "/api/invitacion/{codigo}", ver_invitacion)
        app.router.add_post(p + "/api/registro", registro)
        app.router.add_get(p + "/api/invitaciones", invitaciones)
        app.router.add_post(p + "/api/invitaciones", nueva_invitacion)
        app.router.add_delete(p + "/api/invitaciones/{codigo}", borrar_invitacion)
        app.router.add_post(p + "/api/usuarios/{uid}/nombre", usuario_nombre)
        app.router.add_post(p + "/api/usuarios/{uid}/clave", usuario_clave)
        app.router.add_post(p + "/api/usuarios/{uid}/acceso", usuario_acceso)
        app.router.add_delete(p + "/api/usuarios/{uid}", usuario_borrar)
        app.router.add_get(p + "/api/pc", estado_pc)
        app.router.add_get(p + "/api/partidas", partidas)
        app.router.add_post(p + "/api/partidas", nueva_partida)
        app.router.add_get(p + "/api/partidas/{id}", ver_partida)
        app.router.add_get(p + "/api/partidas/{id}/eventos", eventos_partida)
        app.router.add_get(p + "/api/push", push_estado)
        app.router.add_post(p + "/api/push", push_suscribir)
        app.router.add_post(p + "/api/push/baja", push_baja)
        app.router.add_post(p + "/api/push/probar", push_probar)
        app.router.add_post(p + "/api/push/recibido", push_recibido)
        app.router.add_post(p + "/api/dispositivos", dispositivo_alta)
        app.router.add_post(p + "/api/dispositivos/baja", dispositivo_baja)
        app.router.add_get(p + "/app", a_la_app)
        app.router.add_get(p + "/app/", pagina_app)
        app.router.add_get(p + "/app/Anyone.apk", descargar_app)
        app.router.add_get(p + "/app/version.json", version_app)
        app.router.add_post(p + "/api/partidas/{id}/mensajes", escribir)
        app.router.add_post(p + "/api/partidas/{id}/terminar", terminar)
        app.router.add_post(p + "/api/partidas/{id}/continuar", continuar)
        app.router.add_delete(p + "/api/partidas/{id}", borrar)
        app.router.add_post(p + "/api/partidas/{id}/compartir", compartir)
        app.router.add_delete(p + "/api/partidas/{id}/compartir", dejar_de_compartir)
        app.router.add_static(p + "/static/", WEB, append_version=False)
        # Enlaces compartidos: todo bajo /c/, la única ruta abierta sin Authelia (en el hub: «rutas abiertas» /c/*)
        app.router.add_static(p + "/c/static/", WEB, append_version=False)
        app.router.add_get(p + "/c/api/{clave}", datos_compartida)
        app.router.add_get(p + "/c/{clave}", ver_compartida)

    async def arrancar(app):
        app["tareas"] = [asyncio.create_task(app["motor"].bucle()), asyncio.create_task(app["motor"].vigilar())]

    async def parar(app):
        for t in app["tareas"]:
            t.cancel()

    async def sin_cache(req, resp):
        # La página (también la de la app de Android, que abre esta web) debe ver siempre el JS y el CSS de ahora:
        # sin Cache-Control, el navegador los guarda por su cuenta. Con no-cache se revalidan (ETag, 304).
        if "/static/" in req.path and "Cache-Control" not in resp.headers:
            resp.headers["Cache-Control"] = "no-cache"

    app.on_response_prepare.append(sin_cache)
    app.on_startup.append(arrancar)
    app.on_cleanup.append(parar)
    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    ruta_db = Path(os.environ.get("ANYONE_DB", Path(__file__).resolve().parent.parent / "data" / "anyone.db"))
    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    url, clave = os.environ.get("WORKER_URL", "http://10.0.0.2:8097"), os.environ.get("WORKER_CLAVE", "")
    llms = {"rapida": Worker(url, clave, "rapida"), "fondo": Worker(url, clave, "fondo")}
    llms["traductor"] = llms["fondo"].traducir  # partidas en español (Hy-MT2 en CPU, en el PC)
    # ANYONE_PREFIJO: «/anyone» si también se publica en kobayashi82.net/anyone/ (Caddy sin quitar el prefijo, así
    # Authelia vuelve ahí tras el login). La raíz responde siempre (subdominio propio).
    prefijo = os.environ.get("ANYONE_PREFIJO", "").rstrip("/")
    app = crear_app(DB(ruta_db), llms, ("", prefijo) if prefijo else ("",),
                    authelia=os.environ.get("ANYONE_AUTHELIA", "") == "1")
    web.run_app(app, host=os.environ.get("ANYONE_HOST", "127.0.0.1"), port=int(os.environ.get("ANYONE_PUERTO", 4040)),
                access_log=None, shutdown_timeout=5)


if __name__ == "__main__":
    main()
