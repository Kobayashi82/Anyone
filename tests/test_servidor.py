"""La API del orquestador: usuario por cabecera, partidas ajenas invisibles, validación."""

import asyncio

from aiohttp.test_utils import TestClient, TestServer

from vps.db import DB
from vps.servidor import crear_app


class SinPC:
    def __call__(self, *a, **k):
        from vps.worker_cliente import NoDisponible
        raise NoDisponible("apagado")


def _con_cliente(tmp_path, prueba):
    async def correr():
        app = crear_app(DB(tmp_path / "a.db"), {"rapida": SinPC(), "fondo": SinPC()})
        async with TestClient(TestServer(app)) as c:
            await prueba(c)
    asyncio.run(correr())


def test_sin_usuario(tmp_path, monkeypatch):
    monkeypatch.delenv("ANYONE_USUARIO_DEV", raising=False)

    async def prueba(c):
        r = await c.get("/api/partidas")
        assert r.status == 401
    _con_cliente(tmp_path, prueba)


def test_partidas_por_usuario(tmp_path):
    A, B = {"Remote-User": "ana"}, {"Remote-User": "beto"}

    async def prueba(c):
        r = await c.post("/api/partidas", json={"texto": "x" * 1000, "duracion_min_dias": 3,
                                                "duracion_max_dias": 9}, headers=A)
        pid = (await r.json())["id"]
        assert len(await (await c.get("/api/partidas", headers=A)).json()) == 1
        assert await (await c.get("/api/partidas", headers=B)).json() == []
        assert (await c.get(f"/api/partidas/{pid}", headers=B)).status == 404
        d = await (await c.get(f"/api/partidas/{pid}", headers=A)).json()
        assert d["estado"] == "creando" and len(d["brief"]["texto"]) == 300
        # no se puede escribir mientras se crea, ni en partidas ajenas
        assert (await c.post(f"/api/partidas/{pid}/mensajes", json={"texto": "hi"}, headers=A)).status == 409
        assert (await c.post(f"/api/partidas/{pid}/mensajes", json={"texto": "hi"}, headers=B)).status == 404
        # validación del brief
        for malo in ({"duracion_min_dias": 9, "duracion_max_dias": 3}, {"tono": "horror"},
                     {"duracion_min_dias": "x"}):
            assert (await c.post("/api/partidas", json=malo, headers=A)).status == 400
    _con_cliente(tmp_path, prueba)


def test_pagina_y_estado_pc(tmp_path):
    async def prueba(c):
        r = await c.get("/")
        assert r.status == 200 and "Anyone" in await r.text()
        assert (await c.get("/static/app.js")).status == 200
        d = await (await c.get("/api/pc", headers={"Remote-User": "ana"})).json()
        assert d["pc"]["estado"] == "desconocido"
    _con_cliente(tmp_path, prueba)


def test_con_prefijo_y_en_la_raiz(tmp_path):
    async def correr():
        app = crear_app(DB(tmp_path / "a.db"), {"rapida": SinPC(), "fondo": SinPC()}, ("", "/anyone"))
        async with TestClient(TestServer(app)) as c:
            for base in ("", "/anyone"):
                assert (await c.get(base + "/")).status == 200
                assert (await c.get(base + "/static/app.js")).status == 200
                assert (await c.get(base + "/api/partidas", headers={"Remote-User": "ana"})).status == 200
    asyncio.run(correr())
