"""Cuentas propias: contraseña, sesión por cookie, invitaciones, límite de partidas y Remote-User solo con Authelia."""

import asyncio
import time

from aiohttp.test_utils import TestClient, TestServer

from tests.test_servidor import SinPC
from vps import cuentas
from vps.db import DB
from vps.servidor import crear_app


def _con_cliente(tmp_path, prueba, authelia=False):
    async def correr():
        app = crear_app(DB(tmp_path / "a.db"), {"rapida": SinPC(), "fondo": SinPC()}, authelia=authelia)
        async with TestClient(TestServer(app)) as c:
            await prueba(c, app["db"])
    asyncio.run(correr())


def _admin(db, nombre="koba", clave="clave-de-koba"):
    u = db.usuario(nombre)
    db.x("UPDATE usuarios SET admin = 1 WHERE id = ?", u["id"])
    cuentas.poner_clave(db, u["id"], clave)
    return u


def test_hash_de_clave():
    h = cuentas.hash_clave("secreto123")
    assert h.startswith("scrypt$") and "secreto123" not in h
    assert cuentas.comprobar_clave("secreto123", h)
    assert not cuentas.comprobar_clave("secreto124", h)
    assert not cuentas.comprobar_clave("x", None) and not cuentas.comprobar_clave("x", "basura")
    assert cuentas.hash_clave("secreto123") != h  # con sal


def test_remote_user_solo_con_authelia(tmp_path, monkeypatch):
    monkeypatch.delenv("ANYONE_USUARIO_DEV", raising=False)

    async def sin(c, db):
        assert (await c.get("/api/yo", headers={"Remote-User": "koba"})).status == 401  # cabecera falsificada
    (tmp_path / "1").mkdir()
    _con_cliente(tmp_path / "1", sin)

    async def con(c, db):
        d = await (await c.get("/api/yo", headers={"Remote-User": "koba"})).json()
        assert d["nombre"] == "koba" and d["admin"] and not d["tiene_clave"]
        # primera contraseña: no pide la actual
        assert (await c.post("/api/yo/clave", json={"nueva": "corta"}, headers={"Remote-User": "koba"})).status == 400
        assert (await c.post("/api/yo/clave", json={"nueva": "una-clave-larga"},
                             headers={"Remote-User": "koba"})).status == 200
        # ya con contraseña, entra sin Authelia
        r = await c.post("/api/entrar", json={"nombre": "KOBA", "clave": "una-clave-larga"})
        assert r.status == 200 and cuentas.COOKIE in r.cookies
    (tmp_path / "2").mkdir()
    _con_cliente(tmp_path / "2", con, authelia=True)


def test_entrar_salir_y_freno(tmp_path):
    async def prueba(c, db):
        _admin(db)
        assert (await c.get("/api/yo")).status == 401
        assert (await c.post("/api/entrar", json={"nombre": "koba", "clave": "mal"})).status == 401
        assert (await c.post("/api/entrar", json={"nombre": "nadie", "clave": "mal"})).status == 401
        r = await c.post("/api/entrar", json={"nombre": "koba", "clave": "clave-de-koba"})
        assert r.status == 200
        token = (await r.json())["token"]
        # la cookie queda en el cliente
        assert (await (await c.get("/api/yo")).json())["nombre"] == "koba"
        # y la APK puede usar el token en la cabecera
        c.session.cookie_jar.clear()
        assert (await c.get("/api/yo", headers={"Authorization": f"Bearer {token}"})).status == 200
        assert (await c.post("/api/salir", headers={"Authorization": f"Bearer {token}"})).status == 200
        assert (await c.get("/api/yo", headers={"Authorization": f"Bearer {token}"})).status == 401
        assert not db.q("SELECT 1 FROM sesiones WHERE huella = ?", token)  # solo se guarda la huella
        # demasiados fallos: bloqueado aunque luego acierte
        for _ in range(cuentas.INTENTOS_MAX):
            await c.post("/api/entrar", json={"nombre": "koba", "clave": "mal"})
        assert (await c.post("/api/entrar", json={"nombre": "koba", "clave": "clave-de-koba"})).status == 429
    _con_cliente(tmp_path, prueba)


def test_cambiar_clave_pide_la_actual(tmp_path):
    async def prueba(c, db):
        _admin(db)
        await c.post("/api/entrar", json={"nombre": "koba", "clave": "clave-de-koba"})
        assert (await c.post("/api/yo/clave", json={"actual": "mal", "nueva": "otra-clave-1"})).status == 403
        assert (await c.post("/api/yo/clave", json={"actual": "clave-de-koba", "nueva": "otra-clave-1"})).status == 200
        assert cuentas.entrar(db, "koba", "otra-clave-1") is not None
    _con_cliente(tmp_path, prueba)


def test_cambiar_nombre(tmp_path):
    async def prueba(c, db):
        _admin(db)
        db.usuario("luis")
        await c.post("/api/entrar", json={"nombre": "koba", "clave": "clave-de-koba"})
        assert (await c.post("/api/yo/nombre", json={"nombre": "LUIS"})).status == 400  # de otro
        assert (await c.post("/api/yo/nombre", json={"nombre": "a b"})).status == 400
        assert (await c.post("/api/yo/nombre", json={"nombre": "Koba"})).status == 200  # solo mayúsculas
        assert (await (await c.get("/api/yo")).json())["nombre"] == "Koba"
        assert cuentas.entrar(db, "koba", "clave-de-koba")["nombre"] == "Koba"
    _con_cliente(tmp_path, prueba)


def test_invitacion_y_registro(tmp_path):
    async def prueba(c, db):
        _admin(db)
        await c.post("/api/entrar", json={"nombre": "koba", "clave": "clave-de-koba"})
        codigo = (await (await c.post("/api/invitaciones")).json())["codigo"]
        lista = await (await c.get("/api/invitaciones")).json()
        assert [i["codigo"] for i in lista["invitaciones"]] == [codigo]
        await c.post("/api/salir")
        c.session.cookie_jar.clear()

        assert (await (await c.get(f"/api/invitacion/{codigo}")).json())["de"] == "koba"
        assert (await c.get("/api/invitacion/inventada")).status == 404
        for malo in ({"nombre": "a", "clave": "clave-larga"}, {"nombre": "luis", "clave": "corta"},
                     {"nombre": "Koba", "clave": "clave-larga"}, {"nombre": "luis sin espacios", "clave": "clave-larga"}):
            assert (await c.post("/api/registro", json={"codigo": codigo, **malo})).status == 400
        r = await c.post("/api/registro", json={"codigo": codigo, "nombre": "luis", "clave": "clave-de-luis",
                                                 "idioma_ui": "en"})
        assert r.status == 200
        yo = await (await c.get("/api/yo")).json()
        assert yo["nombre"] == "luis" and not yo["admin"] and yo["limite"] == 2 and yo["idioma_ui"] == "en"
        # la invitación ya no vale
        assert (await c.post("/api/registro", json={"codigo": codigo, "nombre": "otro",
                                                    "clave": "clave-larga"})).status == 400
        # solo el administrador invita
        assert (await c.post("/api/invitaciones")).status == 403
        assert (await c.get("/api/invitaciones")).status == 403
    _con_cliente(tmp_path, prueba)


def test_invitacion_caducada_y_borrada(tmp_path):
    db = DB(tmp_path / "a.db")
    k = _admin(db)
    codigo = cuentas.nueva_invitacion(db, k["id"], ahora=time.time() - (cuentas.INVITACION_DIAS + 1) * 86400)
    assert cuentas.invitacion_valida(db, codigo) is None
    assert cuentas.registrar(db, codigo, "luis", "clave-de-luis")[0] is None


def test_limite_de_partidas_activas(tmp_path):
    async def prueba(c, db):
        k = _admin(db)
        codigo = cuentas.nueva_invitacion(db, k["id"])
        await c.post("/api/registro", json={"codigo": codigo, "nombre": "luis", "clave": "clave-de-luis"})
        ids = []
        for _ in range(cuentas.PARTIDAS_ACTIVAS_MAX):
            r = await c.post("/api/partidas", json={})
            assert r.status == 200
            ids.append((await r.json())["id"])
        assert (await c.post("/api/partidas", json={})).status == 409
        await c.post(f"/api/partidas/{ids[0]}/terminar")
        assert (await c.post("/api/partidas", json={})).status == 200
        # el administrador, sin límite
        c.session.cookie_jar.clear()
        await c.post("/api/entrar", json={"nombre": "koba", "clave": "clave-de-koba"})
        for _ in range(cuentas.PARTIDAS_ACTIVAS_MAX + 1):
            assert (await c.post("/api/partidas", json={})).status == 200
        # y no ve las partidas de luis
        assert all(p["id"] not in ids for p in await (await c.get("/api/partidas")).json())
    _con_cliente(tmp_path, prueba)


def test_el_administrador_gestiona_personas(tmp_path):
    async def prueba(c, db):
        k = _admin(db)
        codigo = cuentas.nueva_invitacion(db, k["id"])
        await c.post("/api/registro", json={"codigo": codigo, "nombre": "luis", "clave": "clave-de-luis"})
        luis = db.uno("SELECT * FROM usuarios WHERE nombre = 'luis'")
        pid = (await (await c.post("/api/partidas", json={})).json())["id"]
        token_luis = c.session.cookie_jar.filter_cookies(c.make_url("/"))[cuentas.COOKIE].value
        # luis no gestiona a nadie
        assert (await c.post(f"/api/usuarios/{k['id']}/acceso", json={"acceso": False})).status == 403
        c.session.cookie_jar.clear()
        await c.post("/api/entrar", json={"nombre": "koba", "clave": "clave-de-koba"})
        # ni el administrador a sí mismo
        assert (await c.delete(f"/api/usuarios/{k['id']}")).status == 403
        # nombre y contraseña nuevos (la contraseña cierra sus sesiones)
        assert (await c.post(f"/api/usuarios/{luis['id']}/nombre", json={"nombre": "koba"})).status == 400
        assert (await c.post(f"/api/usuarios/{luis['id']}/nombre", json={"nombre": "Luisito"})).status == 200
        assert (await c.post(f"/api/usuarios/{luis['id']}/clave", json={"nueva": "nueva-de-luis"})).status == 200
        assert cuentas.usuario_de_sesion(db, token_luis) is None
        assert cuentas.entrar(db, "luisito", "nueva-de-luis") is not None
        # sin acceso: no entra y sus partidas se pausan; con acceso, siguen
        assert (await c.post(f"/api/usuarios/{luis['id']}/acceso", json={"acceso": False})).status == 200
        assert cuentas.entrar(db, "luisito", "nueva-de-luis") is None
        assert db.siguiente_evento(10 ** 11) is None
        db.nuevo_evento(pid, "resumen", 0)
        assert db.siguiente_evento(10 ** 11) is None  # lo nuevo también nace pausado
        lista = await (await c.get("/api/invitaciones")).json()
        assert [u["bloqueado"] for u in lista["usuarios"] if u["nombre"] == "Luisito"] == [True]
        assert (await c.post(f"/api/usuarios/{luis['id']}/acceso", json={"acceso": True})).status == 200
        assert cuentas.entrar(db, "luisito", "nueva-de-luis") is not None
        assert db.siguiente_evento(10 ** 11) is not None
        # borrar: la cuenta y todo lo suyo
        assert (await c.delete(f"/api/usuarios/{luis['id']}")).status == 200
        assert db.uno("SELECT 1 FROM usuarios WHERE id = ?", luis["id"]) is None
        assert db.partida(pid) is None and not db.q("SELECT 1 FROM eventos WHERE partida_id = ?", pid)
        assert not db.q("SELECT 1 FROM invitaciones WHERE usada_por = ?", luis["id"])
    _con_cliente(tmp_path, prueba)
