"""La API del orquestador: usuario por cabecera, partidas ajenas invisibles, validación."""

import asyncio
import json

from aiohttp.test_utils import TestClient, TestServer

from vps.db import DB
from vps.servidor import crear_app


class SinPC:
    def __call__(self, *a, **k):
        from vps.worker_cliente import NoDisponible
        raise NoDisponible("apagado")


def _con_cliente(tmp_path, prueba):
    async def correr():
        app = crear_app(DB(tmp_path / "a.db"), {"rapida": SinPC(), "fondo": SinPC()}, authelia=True)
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
        app = crear_app(DB(tmp_path / "a.db"), {"rapida": SinPC(), "fondo": SinPC()}, ("", "/anyone"), authelia=True)
        async with TestClient(TestServer(app)) as c:
            for base in ("", "/anyone"):
                assert (await c.get(base + "/")).status == 200
                assert (await c.get(base + "/static/app.js")).status == 200
                assert (await c.get(base + "/api/partidas", headers={"Remote-User": "ana"})).status == 200
    asyncio.run(correr())


def test_brief_con_silencio_y_velocidad(tmp_path):
    A = {"Remote-User": "ana"}

    async def prueba(c):
        bien = {"velocidad": 2, "silencio": {"desde": "23:30", "hasta": "07:45", "zona": "Europe/Madrid"}}
        pid = (await (await c.post("/api/partidas", json=bien, headers=A)).json())["id"]
        d = await (await c.get(f"/api/partidas/{pid}", headers=A)).json()
        assert d["brief"]["velocidad"] == 2 and d["brief"]["silencio"]["hasta"] == "07:45"
        sin = await (await c.post("/api/partidas", json={"silencio": None}, headers=A)).json()
        assert (await (await c.get(f"/api/partidas/{sin['id']}", headers=A)).json())["brief"]["silencio"] is None
        for malo in ({"velocidad": 3}, {"silencio": {"desde": "25:00", "hasta": "07:00", "zona": "UTC"}},
                     {"silencio": {"desde": "23:00", "hasta": "07:00", "zona": "Marte/Olympus"}}):
            assert (await c.post("/api/partidas", json=malo, headers=A)).status == 400
    _con_cliente(tmp_path, prueba)


def test_sse(tmp_path):
    A = {"Remote-User": "ana"}

    async def prueba(c):
        pid = (await (await c.post("/api/partidas", json={}, headers=A)).json())["id"]
        db = c.server.app["db"]
        db.guardar_partida(pid, estado="activa", estado_mundo={"en_comunicador": True})
        db.mensaje(pid, "personaje", "anyone?")
        r = await c.get(f"/api/partidas/{pid}/eventos", headers=A)
        assert r.headers["Content-Type"].startswith("text/event-stream")

        async def evento():
            datos = None
            while True:
                linea = (await r.content.readline()).decode().strip()
                if linea.startswith("data: "):
                    datos = json.loads(linea[6:])
                elif not linea and datos:
                    return datos
        d = await asyncio.wait_for(evento(), 5)
        assert [m["texto"] for m in d["mensajes"]] == ["anyone?"] and d["en_comunicador"]
        assert c.server.app["motor"].bus.mirando(pid)
        # lo que escribe el jugador llega por el mismo canal, con su marca
        await c.post(f"/api/partidas/{pid}/mensajes", json={"texto": "yes!"}, headers=A)
        d = await asyncio.wait_for(evento(), 5)
        assert [(m["texto"], m["marca"]) for m in d["mensajes"]] == [("yes!", "recibido")]
        # un mensaje con retraso llega cuando toca, sin que nadie avise
        import time
        db.mensaje(pid, "personaje", "wait", enviado_at=time.time() + 0.5)
        c.server.app["motor"].bus.publicar(pid)
        d = await asyncio.wait_for(evento(), 5)
        while not d["mensajes"]:
            d = await asyncio.wait_for(evento(), 5)
        assert [m["texto"] for m in d["mensajes"]] == ["wait"]
        r.close()
    _con_cliente(tmp_path, prueba)


def test_push(tmp_path):
    A = {"Remote-User": "ana"}

    async def prueba(c):
        d = await (await c.get("/api/push", headers=A)).json()
        assert len(d["clave"]) > 80 and d["suscripciones"] == 0
        clave = "B" + "A" * 86  # 65 bytes en base64url
        sus = {"endpoint": "https://push.example/abc", "keys": {"p256dh": clave, "auth": "AAAAAAAAAAAAAAAAAAAAAA"}}
        assert (await c.post("/api/push", json=sus, headers=A)).status == 200
        assert (await c.post("/api/push", json=sus, headers=A)).status == 200  # repetida: la misma
        assert (await (await c.get("/api/push", headers=A)).json())["suscripciones"] == 1
        malo = dict(sus, endpoint="http://inseguro/")
        assert (await c.post("/api/push", json=malo, headers=A)).status == 400
        await c.post("/api/push/baja", json={"endpoint": sus["endpoint"]}, headers=A)
        assert (await (await c.get("/api/push", headers=A)).json())["suscripciones"] == 0
        # la página como PWA
        assert (await c.get("/sw.js")).status == 200
        m = await (await c.get("/manifest.webmanifest")).json(content_type=None)
        assert m["display"] == "standalone"
    _con_cliente(tmp_path, prueba)


def test_fin_historia_y_continuar(tmp_path):
    A = {"Remote-User": "ana"}

    async def prueba(c):
        db: DB = c.server.app["db"]
        pid = (await (await c.post("/api/partidas", json={}, headers=A)).json())["id"]
        # todavía no ha terminado: ni historia ni continuar
        assert "historia" not in await (await c.get(f"/api/partidas/{pid}", headers=A)).json()
        assert (await c.post(f"/api/partidas/{pid}/continuar", headers=A)).status == 409
        biblia = {"titulo": "T", "personaje": {"nombre": "Ana Ruiz"}, "secretos": [], "brief": {}}
        estado = {"final": {"tipo": "rescate", "motivo": "m", "escena": "e"}, "dia_partida": 7, "salud": 40}
        db.guardar_partida(pid, estado="activa", biblia=biblia, estado_mundo=estado,
                           memoria={"hilos_abiertos": [], "semillas": [], "hechos": []})
        assert (await c.post(f"/api/partidas/{pid}/terminar", headers=A)).status == 200
        d = await (await c.get(f"/api/partidas/{pid}", headers=A)).json()
        assert d["estado"] == "terminada" and d["final"] == "rescate"
        assert d["historia"]["final"]["tipo"] == "rescate" and "brief" not in d["historia"]["biblia"]
        r = await (await c.post(f"/api/partidas/{pid}/continuar", headers=A)).json()
        assert db.partida(r["id"])["partida_anterior_id"] == pid
        # pedirlo otra vez lleva a la misma continuación
        assert (await (await c.post(f"/api/partidas/{pid}/continuar", headers=A)).json())["id"] == r["id"]
        d = await (await c.get(f"/api/partidas/{pid}", headers=A)).json()
        assert d["historia"]["siguiente"] == r["id"]
        assert (await c.post(f"/api/partidas/{pid}/continuar", headers={"Remote-User": "beto"})).status == 404
    _con_cliente(tmp_path, prueba)


def test_app_android(tmp_path, monkeypatch):
    """La app de Android: token de FCM por cuenta, aviso por FCM con id de entrega y su confirmación, la descarga."""
    from vps import fcm
    enviados = []
    monkeypatch.setattr(fcm, "disponible", lambda: True)
    monkeypatch.setattr(fcm, "enviar", lambda token, datos, colapso=None: enviados.append((token, datos)))
    carpeta = tmp_path / "app"
    monkeypatch.setenv("ANYONE_APP", str(carpeta))
    A, B = {"Remote-User": "ana"}, {"Remote-User": "bea"}
    token = "t" * 40

    async def prueba(c):
        assert (await c.post("/api/dispositivos", json={"token": "corto"}, headers=A)).status == 400
        assert (await c.post("/api/dispositivos", json={"token": token}, headers=A)).status == 200
        assert (await c.post("/api/dispositivos", json={"token": token}, headers=A)).status == 200  # el mismo
        assert (await (await c.get("/api/push", headers=A)).json())["dispositivos"] == 1
        # el aviso de prueba sale por FCM con un id de entrega
        assert (await (await c.post("/api/push/probar", headers=A)).json())["enviados"] == 1
        (t, datos), = enviados
        assert t == token and datos["id"] and datos["url"] == "#/"
        db = c.server.app["db"]
        assert db.uno("SELECT recibido FROM entregas WHERE id = ?", datos["id"])["recibido"] is None
        # la confirmación no pide sesión; un id que no existe no hace nada
        assert (await c.post("/api/push/recibido", json={"id": datos["id"]})).status == 200
        assert (await c.post("/api/push/recibido", json={"id": "otro"})).status == 200
        assert db.uno("SELECT recibido FROM entregas WHERE id = ?", datos["id"])["recibido"] is not None
        # el mismo móvil, ahora con otra cuenta: pasa a ser de esa
        await c.post("/api/dispositivos", json={"token": token}, headers=B)
        assert (await (await c.get("/api/push", headers=A)).json())["dispositivos"] == 0
        await c.post("/api/dispositivos/baja", json={"token": token}, headers=B)
        assert (await (await c.get("/api/push", headers=B)).json())["dispositivos"] == 0
        # la descarga: 404 hasta que se publica
        assert (await c.get("/app/")).status == 404
        carpeta.mkdir()
        (carpeta / "Anyone.apk").write_bytes(b"PK apk")
        (carpeta / "version.json").write_text('{"version": "1.0.0", "size": 2500000}')
        r = await c.get("/app", allow_redirects=False)
        assert r.status == 302 and r.headers["Location"] == "app/"
        html = await (await c.get("/app/")).text()
        assert "1.0.0" in html and "2.5 MB" in html
        assert (await (await c.get("/app/version.json")).json())["version"] == "1.0.0"
        r = await c.get("/app/Anyone.apk")
        assert r.status == 200 and await r.read() == b"PK apk"
    _con_cliente(tmp_path, prueba)
