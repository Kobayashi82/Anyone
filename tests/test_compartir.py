"""Borrar partidas y compartirlas con un enlace de solo lectura (…/c/<clave>, sin Authelia)."""

import asyncio
import json
import time

from aiohttp.test_utils import TestClient, TestServer

from tests.test_servidor import SinPC
from vps import juego
from vps.db import DB
from vps.servidor import crear_app

A, B = {"Remote-User": "ana"}, {"Remote-User": "beto"}


def _con_cliente(tmp_path, prueba, prefijos=("",)):
    async def correr():
        app = crear_app(DB(tmp_path / "a.db"), {"rapida": SinPC(), "fondo": SinPC()}, prefijos, authelia=True)
        async with TestClient(TestServer(app)) as c:
            await prueba(c, app["db"])
    asyncio.run(correr())


async def _partida_activa(c, db) -> int:
    pid = (await (await c.post("/api/partidas", json={"texto": "un faro"}, headers=A)).json())["id"]
    db.guardar_partida(pid, estado="activa", titulo="The Lighthouse",
                       biblia={"personaje": {"nombre": "Mara Vell"}, "canal": {"tipo": "radio"}},
                       estado_mundo={"en_comunicador": True})
    ahora = time.time()
    db.mensaje(pid, "personaje", "anyone there?", ahora - 60, texto_es="¿hay alguien?")
    db.mensaje(pid, "jugador", "yes", ahora - 30)
    return pid


def test_borrar(tmp_path):
    async def prueba(c, db):
        pid = await _partida_activa(c, db)
        db.x("INSERT INTO tiradas (partida_id, accion, riesgo, resultado, at) VALUES (?, 'x', 'bajo', 'exito', 0)", pid)
        siguiente = db.nueva_partida(db.usuario("ana")["id"], {"texto": ""}, anterior=pid)
        assert (await c.delete(f"/api/partidas/{pid}", headers=B)).status == 404  # ajena
        assert (await c.delete(f"/api/partidas/{pid}", headers=A)).status == 200
        assert db.partida(pid) is None
        for tabla in ("mensajes", "eventos", "tiradas", "retos"):
            assert not db.q(f"SELECT 1 FROM {tabla} WHERE partida_id = ?", pid)
        assert db.partida(siguiente)["partida_anterior_id"] is None  # la continuación sigue, sin «anterior»
        assert [p["id"] for p in await (await c.get("/api/partidas", headers=A)).json()] == [siguiente]
    _con_cliente(tmp_path, prueba)


def test_evento_de_una_partida_borrada(tmp_path):
    db = DB(tmp_path / "a.db")
    pid = db.nueva_partida(db.usuario("ana")["id"], {"texto": ""})
    ev = db.siguiente_evento(time.time() + 1)
    db.borrar_partida(pid)
    assert juego.atender(db, ev, {"rapida": SinPC(), "fondo": SinPC()}) is None  # no hace nada (ni falla)


def test_compartir_y_dejar_de_compartir(tmp_path):
    async def prueba(c, db):
        pid = await _partida_activa(c, db)
        assert (await c.post(f"/api/partidas/{pid}/compartir", headers=B)).status == 404
        clave = (await (await c.post(f"/api/partidas/{pid}/compartir", headers=A)).json())["clave"]
        assert len(clave) >= 24
        # la misma clave si se vuelve a pedir
        assert (await (await c.post(f"/api/partidas/{pid}/compartir", headers=A)).json())["clave"] == clave
        assert (await (await c.get(f"/api/partidas/{pid}", headers=A)).json())["compartir"] == clave

        # sin cabecera de usuario (no pasa por Authelia): la página y los datos
        r = await c.get(f"/c/{clave}")
        html = await r.text()
        assert r.status == 200 and json.dumps(clave) in html and 'noindex' in html
        assert (await c.get("/c/static/app.js")).status == 200
        d = await (await c.get(f"/c/api/{clave}")).json()
        assert [m["texto"] for m in d["mensajes"]] == ["anyone there?", "yes"]
        assert d["mensajes"][0]["texto_es"] == "¿hay alguien?"
        assert "brief" not in d and "compartir" not in d  # lo del dueño no sale
        assert d["personaje"] == "Mara Vell"
        tras = d["mensajes"][-1]["enviado_at"]
        assert len((await (await c.get(f"/c/api/{clave}?tras={tras}")).json())["mensajes"]) == 1
        # solo lectura: con la clave no se puede escribir en ningún sitio
        assert (await c.post(f"/c/api/{clave}", json={"texto": "hola"})).status == 405

        assert (await c.get("/c/otra-clave-cualquiera")).status == 404
        assert (await c.delete(f"/api/partidas/{pid}/compartir", headers=A)).status == 200
        assert (await c.get(f"/c/{clave}")).status == 404
        assert (await c.get(f"/c/api/{clave}")).status == 404
        # otra vez: clave nueva (el enlace viejo no revive)
        nueva = (await (await c.post(f"/api/partidas/{pid}/compartir", headers=A)).json())["clave"]
        assert nueva != clave
    _con_cliente(tmp_path, prueba)


def test_compartida_con_prefijo_y_borrada(tmp_path):
    async def prueba(c, db):
        pid = await _partida_activa(c, db)
        clave = (await (await c.post(f"/anyone/api/partidas/{pid}/compartir", headers=A)).json())["clave"]
        assert (await c.get(f"/anyone/c/{clave}")).status == 200
        assert (await c.get("/anyone/c/static/app.css")).status == 200
        await c.delete(f"/api/partidas/{pid}", headers=A)
        assert (await c.get(f"/c/{clave}")).status == 404
    _con_cliente(tmp_path, prueba, ("", "/anyone"))


def test_terminada_compartida_ensena_la_historia(tmp_path):
    async def prueba(c, db):
        pid = await _partida_activa(c, db)
        p = db.partida(pid)
        biblia = {**p["biblia"], "titulo": "The Lighthouse", "brief": {"texto": "privado"}}
        db.guardar_partida(pid, estado="terminada", biblia=biblia, estado_mundo={"final": {"tipo": "rescate"}})
        clave = (await (await c.post(f"/api/partidas/{pid}/compartir", headers=A)).json())["clave"]
        d = await (await c.get(f"/c/api/{clave}")).json()
        assert d["historia"]["final"]["tipo"] == "rescate"
        assert "brief" not in d["historia"]["biblia"]
    _con_cliente(tmp_path, prueba)
