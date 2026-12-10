"""El flujo del orquestador con un modelo falso: crear la historia, contestar, irse y volver, el Director."""

import random
from types import SimpleNamespace

import pytest

from vps import juego
from vps.db import DB
from tests.falso import ejemplo

T0 = 1_800_000_000.0  # una hora real fija


class Falso:
    """Turnos del personaje en cola (`turnos`); el resto, ejemplos mínimos del esquema."""

    def __init__(self):
        self.turnos, self.llamadas = [], []

    def __call__(self, mensajes, esquema, *, pensar, nombre="x", **kw):
        self.llamadas.append(SimpleNamespace(mensajes=mensajes, nombre=nombre, pensar=pensar))
        if "mensajes" in esquema["properties"]:  # turno del personaje
            d = self.turnos.pop(0) if self.turnos else {"mensajes": [{"texto": "ok, i'm here", "retraso_seg": 0}],
                                                        "siguiente_despertar": None}
            return SimpleNamespace(datos=d)
        d = ejemplo(esquema, nombre)
        if nombre == "situacion":
            d["hora_mundo"] = "21:30"
        if nombre == "director":
            d["evento"] = {"texto": "a storm is coming", "visible_para_personaje": True, "cuando_minutos": 30}
            d["objetivo_tramo"] = "secure the shelter"
        return SimpleNamespace(datos=d)


@pytest.fixture
def entorno(tmp_path):
    db = DB(tmp_path / "a.db")
    llm = Falso()
    return db, llm, {"rapida": llm, "fondo": llm}


def _siguiente(db, ahora):
    ev = db.siguiente_evento(ahora)
    assert ev is not None
    db.x("UPDATE eventos SET estado = 'hecho' WHERE id = ?", ev["id"])
    return ev


def _crear(db, llms):
    u = db.usuario("koba")
    pid = db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True,
                                     "duracion_min_dias": 5, "duracion_max_dias": 10})
    juego.atender(db, _siguiente(db, T0), llms, ahora=T0, rng=random.Random(1))
    return pid


def test_crear_historia(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    p = db.partida(pid)
    assert p["estado"] == "activa" and p["titulo"]
    assert p["biblia"]["notas_revision"] is not None
    msgs = db.q("SELECT * FROM mensajes WHERE partida_id = ?", pid)
    assert [m["autor"] for m in msgs] == ["personaje"]
    # el reloj de la historia empieza a la hora que dijo el Director
    partida = juego.cargar(db, pid)
    juego.sincronizar(partida, T0)
    assert partida["estado"]["hora_mundo"] == "21:30" and partida["estado"]["dia_partida"] == 1
    juego.sincronizar(partida, T0 + 3 * 3600)
    assert partida["estado"]["hora_mundo"] == "00:30" and partida["estado"]["dia_partida"] == 2


@pytest.mark.parametrize("que", ["abandonar", "borrar"])
def test_abandonada_mientras_se_crea(entorno, monkeypatch, que):
    # Crear la historia tarda minutos: si entretanto la abandona o la borra, no resucita ni escribe nada
    db, llm, llms = entorno
    u = db.usuario("koba")
    pid = db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True,
                                     "duracion_min_dias": 5, "duracion_max_dias": 10})
    generar = juego.biblia.generar

    def generar_y_mientras(*a, **k):
        r = generar(*a, **k)
        juego.terminar(db, pid, T0) if que == "abandonar" else db.borrar_partida(pid)
        return r
    monkeypatch.setattr(juego.biblia, "generar", generar_y_mientras)
    juego.atender(db, _siguiente(db, T0), llms, ahora=T0, rng=random.Random(1))
    p = db.partida(pid)
    assert (p["estado"] == "terminada") if que == "abandonar" else p is None
    assert not db.q("SELECT 1 FROM mensajes WHERE partida_id = ?", pid)
    assert not db.q("SELECT 1 FROM eventos WHERE partida_id = ? AND estado = 'pendiente'", pid)


def test_abandonar_corta_la_creacion(entorno):
    # Se corta en la siguiente llamada al modelo: no se sigue gastando el PC en una partida abandonada
    db, llm, llms = entorno
    u = db.usuario("koba")
    pid = db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True,
                                     "duracion_min_dias": 5, "duracion_max_dias": 10})
    original = Falso.__call__

    def y_abandona(self, *a, **k):
        r = original(self, *a, **k)
        if len(self.llamadas) == 2:
            juego.terminar(db, pid, T0)
        return r
    llm.__class__ = type("FalsoQueAbandona", (Falso,), {"__call__": y_abandona})
    juego.atender(db, _siguiente(db, T0), llms, ahora=T0, rng=random.Random(1))
    assert len(llm.llamadas) == 2  # la tercera ya no se hace
    assert db.partida(pid)["estado"] == "terminada"


def test_contesta_con_retrasos(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    juego.mensaje_jugador(db, pid, "who are you?", ahora=T0 + 60)
    juego.mensaje_jugador(db, pid, "hello??", ahora=T0 + 61)
    assert len(db.q("SELECT * FROM eventos WHERE tipo = 'respuesta'")) == 1  # los lee juntos
    llm.turnos.append({"mensajes": [{"texto": "a", "retraso_seg": 0}, {"texto": "b", "retraso_seg": 30}],
                       "siguiente_despertar": None})
    ev = _siguiente(db, T0 + 70)
    juego.atender(db, ev, llms, ahora=T0 + 70)
    assert "who are you?" in llm.llamadas[-1].mensajes[1]["content"]
    assert "hello??" in llm.llamadas[-1].mensajes[1]["content"]
    nuevos = db.q("SELECT texto, enviado_at FROM mensajes WHERE partida_id = ? AND autor = 'personaje' "
                  "ORDER BY id", pid)[-2:]
    assert [(n["texto"], n["enviado_at"] - (T0 + 70)) for n in nuevos] == [("a", 0), ("b", 30)]
    assert not db.no_leidos(pid)


def test_se_va_y_vuelve(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    juego.mensaje_jugador(db, pid, "go get water", ahora=T0 + 60)
    llm.turnos.append({"mensajes": [{"texto": "going for water", "retraso_seg": 0}],
                       "accion": {"descripcion": "climb down to the stream", "riesgo": "alto"},
                       "siguiente_despertar": {"en_minutos": 45, "motivo": "water", "mensaje_respaldo": "back"}})
    juego.atender(db, _siguiente(db, T0 + 65), llms, ahora=T0 + 65, rng=random.Random(2))
    assert db.partida(pid)["estado_mundo"]["en_comunicador"] is False
    assert db.q("SELECT * FROM tiradas WHERE partida_id = ?", pid)
    # mientras está fuera: el mensaje se guarda pero no hay respuesta
    juego.mensaje_jugador(db, pid, "be careful", ahora=T0 + 600)
    assert not db.pendiente(pid, "respuesta")
    # (si la tirada falla, el Director revisa: aquí no interesa)
    db.x("UPDATE eventos SET estado = 'cancelado' WHERE tipo = 'director'")
    assert db.siguiente_evento(T0 + 600) is None
    ev = _siguiente(db, T0 + 65 + 45 * 60)
    assert ev["tipo"] == "despertar"
    juego.atender(db, ev, llms, ahora=T0 + 65 + 45 * 60)
    prompt = llm.llamadas[-1].mensajes[1]["content"]
    assert "be careful" in prompt and "45 minutes" in prompt and "Result of what you tried" in prompt
    e = db.partida(pid)["estado_mundo"]
    assert e["en_comunicador"] is True and not db.no_leidos(pid)


def test_director_cada_n_turnos(entorno, monkeypatch):
    db, llm, llms = entorno
    monkeypatch.setattr(juego, "TURNOS_POR_REVISION", 2)
    pid = _crear(db, llms)  # turno 1
    juego.mensaje_jugador(db, pid, "hi", ahora=T0 + 10)
    juego.atender(db, _siguiente(db, T0 + 20), llms, ahora=T0 + 20)  # turno 2 → director
    ev = _siguiente(db, T0 + 20)
    assert ev["tipo"] == "director"
    juego.atender(db, ev, llms, ahora=T0 + 20)
    assert llm.llamadas[-1].pensar
    assert db.partida(pid)["estado_mundo"]["objetivo_tramo"] == "secure the shelter"
    juego.cancelar_espera(db, pid)  # (si nadie contesta se iría: aquí no interesa)
    # el evento visible llega como suceso a los 30 minutos
    assert db.siguiente_evento(T0 + 20 + 29 * 60) is None
    ev = _siguiente(db, T0 + 20 + 30 * 60)
    assert ev["tipo"] == "suceso"
    juego.atender(db, ev, llms, ahora=T0 + 20 + 30 * 60)
    assert "a storm is coming" in llm.llamadas[-1].mensajes[1]["content"]
