"""Servidor web del orquestador (aiohttp): la API del juego y la página.

Va detrás de Caddy + Authelia en kobayashi82.net/anyone/ (ANYONE_PREFIJO=/anyone): el usuario llega en la cabecera
Remote-User. Las rutas de la página son relativas, así que también funciona en un subdominio propio.

Configuración por variables de entorno (en el VPS, /etc/anyone/anyone.conf):
    ANYONE_DB            ruta de la base de datos (data/anyone.db)
    ANYONE_HOST/PUERTO   dónde escucha (127.0.0.1:4040)
    WORKER_URL           el worker del PC (http://10.0.0.2:8097)
    WORKER_CLAVE         su clave
    ANYONE_PREFIJO       ruta bajo la que se publica («/anyone»; vacío en un subdominio propio)
    ANYONE_USUARIO_DEV   solo para probar en local sin Authelia: usuario fijo
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path

from aiohttp import web

from vps import juego
from vps.db import DB
from vps.motor import Motor
from vps.worker_cliente import Worker

WEB = Path(__file__).resolve().parent / "web"
BRIEF_TEXTO_MAX = 300
MENSAJE_MAX = 2000

log = logging.getLogger("servidor")


def usuario(req: web.Request):
    nombre = req.headers.get("Remote-User", "").strip() or os.environ.get("ANYONE_USUARIO_DEV", "")
    if not nombre:
        raise web.HTTPUnauthorized(text="Sin usuario (falta Authelia)")
    return req.app["db"].usuario(nombre)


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
    ultimo = db.uno("SELECT autor, texto, enviado_at FROM mensajes WHERE partida_id = ? AND enviado_at <= ? "
                    "ORDER BY enviado_at DESC, id DESC LIMIT 1", p["id"], ahora)
    e = p["estado_mundo"] or {}
    return {
        "id": p["id"], "titulo": p["titulo"], "estado": p["estado"], "creada": p["creada"],
        "actualizada": p["actualizada"],
        "personaje": (p["biblia"] or {}).get("personaje", {}).get("nombre", ""),
        "en_comunicador": bool(e.get("en_comunicador")),
        "escribiendo": escribiendo(db, p["id"], ahora),
        "ultimo": dict(ultimo) if ultimo else None,
    }


def escribiendo(db: DB, pid: int, ahora: float) -> bool:
    """«Escribiendo…»: hay una respuesta generándose o mensajes del personaje que aún no han llegado."""
    if db.uno("SELECT 1 FROM eventos WHERE partida_id = ? AND tipo IN ('respuesta', 'suceso', 'despertar') "
              "AND estado = 'haciendo'", pid):
        return True
    return db.uno("SELECT 1 FROM mensajes WHERE partida_id = ? AND autor = 'personaje' AND enviado_at > ?",
                  pid, ahora) is not None


# --- rutas ---------------------------------------------------------------------------------------------------------

async def yo(req):
    u = usuario(req)
    return web.json_response({"nombre": u["nombre"], "idioma_ui": u["idioma_ui"]})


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
    tono = d.get("tono", "balanced")
    if tono not in ("balanced", "more humor", "more drama"):
        raise web.HTTPBadRequest(text="tono")
    brief = {"texto": str(d.get("texto", "")).strip()[:BRIEF_TEXTO_MAX], "tono": tono,
             "puede_morir": bool(d.get("puede_morir", True)), "duracion_min_dias": minimo,
             "duracion_max_dias": maximo}
    pid = req.app["db"].nueva_partida(u["id"], brief, idioma="en")
    req.app["motor"].despertar()
    return web.json_response({"id": pid})


async def ver_partida(req):
    p = partida_del_usuario(req)
    db: DB = req.app["db"]
    ahora = time.time()
    # «tras»: la hora de llegada del último mensaje que ya tiene la página (por hora, no por id: un mensaje del
    # personaje que llega con retraso puede tener un id menor que uno del jugador escrito después)
    try:
        tras = float(req.query.get("tras", 0))
    except ValueError:
        tras = 0.0
    filas = db.q("SELECT id, autor, texto, enviado_at FROM mensajes WHERE partida_id = ? AND enviado_at >= ? "
                 "AND enviado_at <= ? AND autor != 'sistema' ORDER BY enviado_at, id", p["id"], tras, ahora)
    proximo = db.uno("SELECT MIN(enviado_at) AS t FROM mensajes WHERE partida_id = ? AND enviado_at > ?",
                     p["id"], ahora)
    r = _resumen(db, p, ahora)
    r["mensajes"] = [dict(f) for f in filas]
    r["proximo_en"] = round(proximo["t"] - ahora, 1) if proximo and proximo["t"] else None
    r["brief"] = p["brief"]
    if p["estado"] == "terminada":
        r["biblia"] = p["biblia"]
    return web.json_response(r)


async def escribir(req):
    p = partida_del_usuario(req)
    if p["estado"] != "activa":
        raise web.HTTPConflict(text="La partida no está activa")
    d = await req.json()
    texto = str(d.get("texto", "")).strip()
    if not texto or len(texto) > MENSAJE_MAX:
        raise web.HTTPBadRequest(text="texto")
    mid = juego.mensaje_jugador(req.app["db"], p["id"], texto)
    req.app["motor"].despertar()
    return web.json_response({"id": mid})


async def terminar(req):
    """Abandonar una partida (en la fase 3 llega el fin de verdad, con la biblia)."""
    p = partida_del_usuario(req)
    db: DB = req.app["db"]
    db.guardar_partida(p["id"], estado="terminada", terminada=time.time())
    db.x("UPDATE eventos SET estado = 'cancelado' WHERE partida_id = ? AND estado = 'pendiente'", p["id"])
    return web.json_response({"ok": True})


async def inicio(req):
    return web.FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


# --- arranque ------------------------------------------------------------------------------------------------------

def crear_app(db: DB, llms: dict, prefijos: tuple[str, ...] = ("",)) -> web.Application:
    """prefijos: rutas bajo las que responde la página («» en un subdominio propio, «/anyone» en el dominio
    principal). Puede haber varias a la vez, para pasar de una a otra sin romper nada."""
    app = web.Application(client_max_size=64 * 1024)
    app["db"] = db
    app["motor"] = Motor(db, llms)
    for p in prefijos:
        p = p.rstrip("/")
        app.router.add_get(p + "/", inicio)
        app.router.add_get(p + "/api/yo", yo)
        app.router.add_post(p + "/api/yo/idioma", idioma_ui)
        app.router.add_get(p + "/api/pc", estado_pc)
        app.router.add_get(p + "/api/partidas", partidas)
        app.router.add_post(p + "/api/partidas", nueva_partida)
        app.router.add_get(p + "/api/partidas/{id}", ver_partida)
        app.router.add_post(p + "/api/partidas/{id}/mensajes", escribir)
        app.router.add_post(p + "/api/partidas/{id}/terminar", terminar)
        app.router.add_static(p + "/static/", WEB, append_version=False)

    async def arrancar(app):
        app["tarea"] = asyncio.create_task(app["motor"].bucle())

    async def parar(app):
        app["tarea"].cancel()

    app.on_startup.append(arrancar)
    app.on_cleanup.append(parar)
    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    ruta_db = Path(os.environ.get("ANYONE_DB", Path(__file__).resolve().parent.parent / "data" / "anyone.db"))
    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    url, clave = os.environ.get("WORKER_URL", "http://10.0.0.2:8097"), os.environ.get("WORKER_CLAVE", "")
    llms = {"rapida": Worker(url, clave, "rapida"), "fondo": Worker(url, clave, "fondo")}
    # ANYONE_PREFIJO: «/anyone» si también se publica en kobayashi82.net/anyone/ (Caddy sin quitar el prefijo, así
    # Authelia vuelve ahí tras el login). La raíz responde siempre (subdominio propio).
    prefijo = os.environ.get("ANYONE_PREFIJO", "").rstrip("/")
    app = crear_app(DB(ruta_db), llms, ("", prefijo) if prefijo else ("",))
    web.run_app(app, host=os.environ.get("ANYONE_HOST", "127.0.0.1"), port=int(os.environ.get("ANYONE_PUERTO", 4040)),
                access_log=None)


if __name__ == "__main__":
    main()
