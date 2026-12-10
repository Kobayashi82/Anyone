"""Fase 2: horas de silencio, velocidad del tiempo, marcas según el canal, respaldos sin PC, la cola y Web Push."""

import asyncio
import json
import random
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from tests.test_juego import Falso, _siguiente
from vps import juego, motor as motor_mod, webpush
from vps.db import DB
from vps.worker_cliente import NoDisponible

MADRID = ZoneInfo("Europe/Madrid")
SILENCIO = {"desde": "23:00", "hasta": "08:00", "zona": "Europe/Madrid"}


def ts(texto: str) -> float:
    return datetime.fromisoformat(texto).replace(tzinfo=MADRID).timestamp()


T0 = ts("2027-03-10 12:00")  # mediodía en Madrid


def _crear(db, llms, **brief):
    u = db.usuario("koba")
    pid = db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True, "duracion_min_dias": 5,
                                     "duracion_max_dias": 10, "silencio": SILENCIO, **brief})
    juego.atender(db, _siguiente(db, T0), llms, ahora=T0, rng=random.Random(1))
    return pid


def _canal(db, pid, **canal):
    p = db.partida(pid)
    p["biblia"]["canal"].update(canal)
    db.guardar_partida(pid, biblia=p["biblia"])


def _estado(db, pid, **cambios):
    p = db.partida(pid)
    p["estado_mundo"].update(cambios)
    db.guardar_partida(pid, estado_mundo=p["estado_mundo"])
    if cambios.get("en_comunicador") is False:
        juego.cancelar_espera(db, pid)  # se ha ido: ya no espera respuesta


@pytest.fixture
def entorno(tmp_path):
    db = DB(tmp_path / "a.db")
    llm = Falso()
    return db, llm, {"rapida": llm, "fondo": llm}


# --- horas de silencio ---------------------------------------------------------------------------------------------

def test_silencio():
    brief = {"silencio": SILENCIO}
    assert not juego.en_silencio(brief, ts("2027-03-10 22:59"))
    assert juego.en_silencio(brief, ts("2027-03-10 23:00"))
    assert juego.en_silencio(brief, ts("2027-03-11 03:00"))
    assert not juego.en_silencio(brief, ts("2027-03-11 08:00"))
    assert juego.fin_silencio(brief, ts("2027-03-10 23:30")) == ts("2027-03-11 08:00")
    assert juego.fin_silencio(brief, ts("2027-03-11 07:00")) == ts("2027-03-11 08:00")
    assert juego.fin_silencio(brief, T0) == T0
    assert not juego.en_silencio({"silencio": None}, ts("2027-03-11 03:00"))
    # de día (silencio de 14:00 a 16:00) y partidas antiguas sin el ajuste (el de por defecto)
    assert juego.en_silencio({"silencio": {"desde": "14:00", "hasta": "16:00", "zona": "Europe/Madrid"}},
                             ts("2027-03-10 15:00"))
    assert juego.en_silencio({}, ts("2027-03-11 03:00"))


def test_despertar_en_silencio_se_aplaza(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    salida = ts("2027-03-10 22:30")
    db.nuevo_evento(pid, "despertar", ts("2027-03-10 23:30"),
                    {"en_minutos": 60, "motivo": "firewood", "mensaje_respaldo": "back", "salio_at": salida})
    _estado(db, pid, en_comunicador=False)
    ev = _siguiente(db, ts("2027-03-10 23:30"))
    with pytest.raises(juego.Aplazar) as a:
        juego.atender(db, ev, llms, ahora=ts("2027-03-10 23:30"), rng=random.Random(3))
    assert ts("2027-03-11 08:00") <= a.value.hasta <= ts("2027-03-11 08:20")
    assert a.value.payload["noche"] is True
    # Al volver por la mañana, sabe que se le hizo de noche y cuánto tiempo pasó de verdad
    db.x("UPDATE eventos SET estado = 'pendiente', wake_at = ?, payload_json = ? WHERE id = ?",
         a.value.hasta, json.dumps(a.value.payload), ev["id"])
    ev = _siguiente(db, a.value.hasta)
    juego.atender(db, ev, llms, ahora=ts("2027-03-11 08:10"))
    prompt = llm.llamadas[-1].mensajes[1]["content"]
    assert "night came and you slept" in prompt and "after 580 minutes" in prompt


def test_silencio_no_cuenta_si_el_jugador_esta_escribiendo(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    _estado(db, pid, en_comunicador=False)
    juego.mensaje_jugador(db, pid, "still up", ahora=ts("2027-03-10 23:20"))
    db.nuevo_evento(pid, "despertar", ts("2027-03-10 23:30"), {"en_minutos": 30, "motivo": "x",
                                                               "mensaje_respaldo": "back"})
    juego.atender(db, _siguiente(db, ts("2027-03-10 23:30")), llms, ahora=ts("2027-03-10 23:30"))
    assert db.partida(pid)["estado_mundo"]["en_comunicador"] is True


# --- velocidad -----------------------------------------------------------------------------------------------------

def test_velocidad(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms, velocidad=4)
    partida = juego.cargar(db, pid)
    juego.sincronizar(partida, T0 + 3600)  # una hora real son cuatro del mundo
    assert partida["estado"]["hora_mundo"] == "01:30" and partida["estado"]["dia_partida"] == 2
    juego.mensaje_jugador(db, pid, "go", ahora=T0 + 60)
    llm.turnos.append({"mensajes": [{"texto": "going", "retraso_seg": 0}],
                       "siguiente_despertar": {"en_minutos": 120, "motivo": "water", "mensaje_respaldo": "back"}})
    juego.atender(db, _siguiente(db, T0 + 62), llms, ahora=T0 + 62)
    ev = db.pendiente(pid, "despertar")
    assert ev["wake_at"] - (T0 + 62) == pytest.approx(30 * 60, abs=2)  # 120 minutos del mundo = 30 reales


# --- el comunicador: marcas y límite -------------------------------------------------------------------------------

def _marcas(db, pid, ahora=None):
    from vps.servidor import marca
    return [marca(f, ahora) for f in db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'jugador' ORDER BY id",
                                   pid)]


@pytest.mark.parametrize("mecanica,encendido,esperado", [
    ("mensajes", True, "recibido"), ("mensajes", False, "enviado"), ("terminal", False, "recibido"),
    ("directo", True, "perdido")])
def test_marcas_segun_el_canal(entorno, mecanica, encendido, esperado):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    _canal(db, pid, mecanica=mecanica)
    juego.mensaje_jugador(db, pid, "here", ahora=T0 + 10)
    assert _marcas(db, pid, T0 + 10) == ["recibido"]  # en el comunicador: llega siempre
    assert _marcas(db, pid, T0 + 10 + juego.LEIDO_AL_LLEGAR) == ["leido"]  # lo tiene abierto
    juego.atender(db, _siguiente(db, T0 + 15), llms, ahora=T0 + 15)
    assert _marcas(db, pid) == ["leido"]
    _estado(db, pid, en_comunicador=False, dispositivo_encendido=encendido)
    juego.mensaje_jugador(db, pid, "are you there?", ahora=T0 + 60)
    assert _marcas(db, pid)[-1] == esperado
    # al volver: lee lo que le llegó; lo perdido no le llega nunca
    db.nuevo_evento(pid, "despertar", T0 + 120, {"en_minutos": 1, "motivo": "x", "mensaje_respaldo": "back"})
    juego.atender(db, _siguiente(db, T0 + 120), llms, ahora=T0 + 120)
    prompt = llm.llamadas[-1].mensajes[1]["content"]
    assert ("are you there?" in prompt) == (mecanica != "directo")
    assert _marcas(db, pid)[-1] == ("perdido" if mecanica == "directo" else "leido")


def test_dispositivo_encendido_en_el_esquema(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    _canal(db, pid, mecanica="mensajes")
    juego.mensaje_jugador(db, pid, "go", ahora=T0 + 10)
    llm.turnos.append({"mensajes": [{"texto": "phone off, bye", "retraso_seg": 0}],
                       "siguiente_despertar": {"en_minutos": 30, "motivo": "save battery", "mensaje_respaldo": "on",
                                               "dispositivo_encendido": False}})
    juego.atender(db, _siguiente(db, T0 + 12), llms, ahora=T0 + 12)
    assert "dispositivo_encendido" in llm.llamadas[-1].mensajes[1]["content"]
    juego.mensaje_jugador(db, pid, "hello?", ahora=T0 + 60)
    assert _marcas(db, pid)[-1] == "enviado"


def test_partir():
    assert juego.partir("hola", 0) == ["hola"]
    trozos = juego.partir("uno dos tres cuatro cinco seis", 10)
    assert trozos == ["uno dos", "tres", "cuatro", "cinco seis"] and all(len(t) <= 10 for t in trozos)
    assert juego.partir("x" * 25, 10) == ["x" * 10, "x" * 10, "x" * 5]


def test_mensaje_largo_se_parte(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    _canal(db, pid, limite_caracteres=20)
    ids = juego.mensaje_jugador(db, pid, "this is a message that is far too long for a pager", ahora=T0 + 5)
    assert len(ids) == 3
    assert len(db.q("SELECT * FROM eventos WHERE tipo = 'respuesta'")) == 1


# --- sin PC: respaldos -------------------------------------------------------------------------------------------

def test_respaldo_del_despertar(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    _estado(db, pid, en_comunicador=False, dispositivo_encendido=False)
    juego.mensaje_jugador(db, pid, "did you find water?", ahora=T0 + 60)
    ev_id = db.nuevo_evento(pid, "despertar", T0 + 600, {"en_minutos": 10, "motivo": "water",
                                                         "mensaje_respaldo": "back. soaked."})
    ev = db.uno("SELECT * FROM eventos WHERE id = ?", ev_id)
    assert juego.tiene_respaldo(ev)
    assert juego.respaldo(db, ev, T0 + 900) == "mensaje de respaldo"
    ultimo = db.q("SELECT * FROM mensajes WHERE partida_id = ? ORDER BY id DESC LIMIT 1", pid)[0]
    assert (ultimo["autor"], ultimo["texto"]) == ("personaje", "back. soaked.")
    # sin PC no puede contestar: deja el mensaje y se va (no se queda «en el comunicador»)
    assert db.partida(pid)["estado_mundo"]["en_comunicador"] is False
    assert _marcas(db, pid)[-1] == "recibido"  # le ha llegado, pero lo contestará la IA cuando haya PC
    db.x("UPDATE eventos SET estado = 'hecho' WHERE id = ?", ev_id)  # lo hace el motor
    vuelta = db.pendiente(pid, "despertar")
    assert json.loads(vuelta["payload_json"])["tras_respaldo"] and not juego.tiene_respaldo(vuelta)
    juego.mensaje_jugador(db, pid, "hello??", ahora=T0 + 950)
    assert db.pendiente(pid, "respuesta") is None  # no está: ni respuesta ni «escribiendo…»
    # cuando vuelve el PC, vuelve ya y contesta lo pendiente sabiendo lo que pasó
    db.x("UPDATE eventos SET wake_at = ?, fallo_desde = ? WHERE id = ?", T0 + 2000, T0 + 960, vuelta["id"])
    juego.al_volver_el_pc(db, T0 + 1000)
    juego.atender(db, _siguiente(db, T0 + 1000), llms, ahora=T0 + 1000)
    assert db.partida(pid)["estado_mundo"]["en_comunicador"] is True
    assert _marcas(db, pid) == ["leido", "leido"]
    prompt = llm.llamadas[-1].mensajes[1]["content"]
    assert "hello??" in prompt
    assert "did you find water?" in prompt and "back. soaked." in prompt and "only had time" in prompt


def test_sin_senal_y_reconexion(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    juego.mensaje_jugador(db, pid, "what now?", ahora=T0 + 60)
    ev = _siguiente(db, T0 + 62)
    assert juego.respaldo(db, ev, T0 + 300) == "sin señal"
    sistema = db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'sistema'", pid)
    assert [s["texto"] for s in sistema] == ["sin_senal"]
    e = db.partida(pid)["estado_mundo"]
    assert e["en_comunicador"] is False and e["sin_senal"] is True
    vuelta = db.pendiente(pid, "despertar")
    assert not juego.tiene_respaldo(vuelta)  # vuelve cuando haya PC, sin mensaje inventado
    juego.mensaje_jugador(db, pid, "hello??", ahora=T0 + 400)
    assert _marcas(db, pid)[-1] == "enviado"  # sin señal no llega
    juego.atender(db, _siguiente(db, vuelta["wake_at"]), llms, ahora=T0 + 1500)
    prompt = llm.llamadas[-1].mensajes[1]["content"]
    assert "connection dropped" in prompt and "what now?" in prompt and "hello??" in prompt
    assert "sin_senal" not in prompt  # los mensajes del sistema no los ve el modelo
    assert "sin_senal" not in db.partida(pid)["estado_mundo"]


def test_suceso_sin_pc_llega_al_volver(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    ev_id = db.nuevo_evento(pid, "suceso", T0 + 60, {"texto": "the generator dies"})
    juego.respaldo(db, db.uno("SELECT * FROM eventos WHERE id = ?", ev_id), T0 + 700)
    vuelta = db.pendiente(pid, "despertar")
    juego.atender(db, vuelta, llms, ahora=T0 + 1300)
    assert "the generator dies" in llm.llamadas[-1].mensajes[1]["content"]


# --- la cola -------------------------------------------------------------------------------------------------------

class SinPC:
    def __init__(self, motivo="apagado"):
        self.motivo = motivo

    def __call__(self, *a, **k):
        raise NoDisponible(self.motivo, "prueba")


def test_cola_reintenta_y_luego_respaldo(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    juego.mensaje_jugador(db, pid, "hi")

    async def correr():
        m = motor_mod.Motor(db, {"rapida": SinPC(), "fondo": SinPC()})
        ev = db.siguiente_evento(10 ** 11)
        await m._hacer(ev)
        ev = db.uno("SELECT * FROM eventos WHERE id = ?", ev["id"])
        assert ev["estado"] == "pendiente" and ev["fallo_desde"] and ev["intentos"] == 1
        assert m.pc["estado"] == "apagado"
        # pasado el margen: se corta la señal
        db.x("UPDATE eventos SET fallo_desde = fallo_desde - 3600 WHERE id = ?", ev["id"])
        await m._hacer(db.uno("SELECT * FROM eventos WHERE id = ?", ev["id"]))
        ev = db.uno("SELECT * FROM eventos WHERE id = ?", ev["id"])
        assert ev["estado"] == "hecho" and ev["error"].startswith("respaldo: sin señal")
    asyncio.run(correr())


def test_cola_sin_respaldo_espera_al_pc(entorno):
    db, llm, llms = entorno
    u = db.usuario("koba")
    db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True, "duracion_min_dias": 5,
                               "duracion_max_dias": 10})

    async def correr():
        m = motor_mod.Motor(db, {"rapida": SinPC("ocupado"), "fondo": SinPC("ocupado")})
        for _ in range(6):
            db.x("UPDATE eventos SET fallo_desde = fallo_desde - 86400 WHERE fallo_desde IS NOT NULL")
            await m._hacer(db.uno("SELECT * FROM eventos"))
        ev = db.uno("SELECT * FROM eventos")
        assert ev["estado"] == "pendiente" and ev["intentos"] == 6
        assert ev["wake_at"] - ev["fallo_desde"] > 86400  # espera creciente, con tope
    asyncio.run(correr())


def test_avisos_una_vez_y_no_si_se_esta_mirando(entorno, monkeypatch):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    enviados = []
    monkeypatch.setattr(motor_mod.Motor, "_push", lambda self, pid, msgs: enviados.append((pid, len(msgs))))

    db.x("UPDATE mensajes SET notificado = 1")  # el primer mensaje es de 2027 (T0): fuera
    db.mensaje(pid, "personaje", "anyone?")
    db.mensaje(pid, "jugador", "yes")  # lo del jugador no se avisa

    async def correr():
        m = motor_mod.Motor(db, llms)
        await m.avisar()
        assert enviados == [(pid, 1)]
        await m.avisar()
        assert enviados == [(pid, 1)]  # una sola vez
        q = m.bus.suscribir(pid)
        db.mensaje(pid, "personaje", "psst")
        await m.avisar()
        assert enviados == [(pid, 1)] and q.qsize() == 1  # mirando: sin push, pero la página se entera
    asyncio.run(correr())


# --- Web Push ------------------------------------------------------------------------------------------------------

def _descifrar(privada: ec.EllipticCurvePrivateKey, auth: bytes, cuerpo: bytes) -> bytes:
    """El lado del navegador (RFC 8291), para comprobar el cifrado."""
    sal, largo = cuerpo[:16], cuerpo[20]
    publica_as = cuerpo[21:21 + largo]
    publica_ua = privada.public_key().public_bytes(serialization.Encoding.X962,
                                                   serialization.PublicFormat.UncompressedPoint)
    compartido = privada.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), publica_as))
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + publica_ua + publica_as).derive(compartido)
    cek = HKDF(hashes.SHA256(), 16, sal, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, sal, b"Content-Encoding: nonce\x00").derive(ikm)
    claro = AESGCM(cek).decrypt(nonce, cuerpo[21 + largo:], None)
    assert claro.endswith(b"\x02")
    return claro[:-1]


def test_cifrado_web_push():
    ua = ec.generate_private_key(ec.SECP256R1())
    auth = b"0123456789abcdef"
    p256dh = webpush.b64(ua.public_key().public_bytes(serialization.Encoding.X962,
                                                      serialization.PublicFormat.UncompressedPoint))
    cuerpo = webpush.cifrar(p256dh, webpush.b64(auth), "¿hay alguien?".encode())
    assert _descifrar(ua, auth, cuerpo).decode() == "¿hay alguien?"


def test_vapid():
    v = webpush.Vapid()
    v2 = webpush.Vapid(v.pem())
    assert v2.publica == v.publica and len(webpush.deb64(v.publica)) == 65
    cab = v.cabecera("https://fcm.googleapis.com/fcm/send/abc")
    t, k = cab.removeprefix("vapid t=").split(", k=")
    assert k == v.publica
    cabecera, datos, firma = t.split(".")
    claims = json.loads(webpush.deb64(datos))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"].startswith("https://")
    crudo = webpush.deb64(firma)
    der = encode_dss_signature(int.from_bytes(crudo[:32], "big"), int.from_bytes(crudo[32:], "big"))
    v.clave.public_key().verify(der, f"{cabecera}.{datos}".encode(), ec.ECDSA(hashes.SHA256()))


def test_lee_antes_de_escribir(entorno):
    from vps.servidor import escribiendo, estado_partida
    db, llm, llms = entorno
    pid = _crear(db, llms)
    db.x("UPDATE mensajes SET enviado_at = ? WHERE partida_id = ?", T0, pid)
    # con el comunicador abierto, leído al llegar (como en WhatsApp), sea largo o corto
    juego.mensaje_jugador(db, pid, "first", ahora=T0 + 10)
    juego.mensaje_jugador(db, pid, "a much longer second one, seen at once", ahora=T0 + 10.5)
    leido = T0 + 10.5 + juego.LEIDO_AL_LLEGAR
    db.x("UPDATE eventos SET estado = 'haciendo' WHERE tipo = 'respuesta'")  # se está generando
    assert not escribiendo(db, pid, T0 + 10.6)  # primero sale leído
    assert escribiendo(db, pid, leido + 0.01)
    d = estado_partida(db, db.partida(pid), T0 + 10.6)
    assert abs(d["proximo_en"] - (T0 + 10 + juego.LEIDO_AL_LLEGAR - (T0 + 10.6))) < 0.01
    assert list(d["marcas"].values()) == ["recibido", "recibido"]
    assert sorted(estado_partida(db, db.partida(pid), T0 + 11.1)["marcas"].values()) == ["leido", "recibido"]
    # los dos salen leídos aunque conteste a la vez
    assert list(estado_partida(db, db.partida(pid), leido)["marcas"].values()) == ["leido", "leido"]


class PCApagado:
    def __init__(self):
        self.llamadas = 0

    def estado(self):
        raise NoDisponible("apagado", "prueba")

    def __call__(self, *a, **k):
        self.llamadas += 1
        raise NoDisponible("apagado", "prueba")


def test_sin_pc_no_se_pone_a_escribir(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    juego.mensaje_jugador(db, pid, "hi")
    pc = PCApagado()
    estados = []

    async def correr():
        m = motor_mod.Motor(db, {"rapida": pc, "fondo": pc})
        orig = m.bus.publicar
        m.bus.publicar = lambda p=None: (estados.append(db.uno("SELECT estado FROM eventos WHERE tipo = 'respuesta'")
                                                        ["estado"]), orig(p))
        await m._hacer(db.siguiente_evento(10 ** 11))
        assert m.pc["estado"] == "apagado"
    asyncio.run(correr())
    assert pc.llamadas == 0 and "haciendo" not in estados
    ev = db.uno("SELECT * FROM eventos WHERE tipo = 'respuesta'")
    assert ev["estado"] == "pendiente" and ev["intentos"] == 1 and ev["fallo_desde"]
