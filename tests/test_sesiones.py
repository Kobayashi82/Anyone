"""Sesiones cortas: la guía del Director, el tope de la sesión, la espera sin respuesta y las ráfagas en orden."""

import json
import random

from comun import esquemas
from tests.test_juego import T0, _crear, _siguiente, entorno  # noqa: F401 (fixture)
from vps import juego


def _se_va(minutos=40, eleccion=None):
    return {"mensajes": [{"texto": "going now", "retraso_seg": 0}], "eleccion": eleccion,
            "siguiente_despertar": {"en_minutos": minutos, "motivo": "checking the roof", "mensaje_respaldo": "back"}}


def test_la_historia_empieza_con_guia(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    nombres = [x.nombre for x in llm.llamadas]
    assert "preparar" in nombres and nombres.index("preparar") < len(nombres) - 1  # antes del primer mensaje
    g = db.partida(pid)["memoria"]["guia"]
    assert g["pasos"] and len(g["decision"]["opciones"]) >= 2
    primero = llm.llamadas[-1].mensajes
    assert "The situation:" in primero[1]["content"]          # el gancho
    assert "# The decision ahead" in primero[1]["content"]    # la decisión de la sesión
    assert "Your tone:" in primero[0]["content"]


def test_sin_respuesta_se_va(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)  # se queda en el comunicador esperando
    ev = db.pendiente(pid, "espera")
    assert ev is not None and ev["wake_at"] >= T0 + juego.ESPERA
    llm.turnos.append(_se_va())
    juego.atender(db, _siguiente(db, ev["wake_at"]), llms, ahora=ev["wake_at"])
    llamada = llm.llamadas[-1]
    assert "Nobody has answered" in llamada.mensajes[1]["content"]
    assert db.partida(pid)["estado_mundo"]["en_comunicador"] is False
    assert db.pendiente(pid, "despertar") and not db.pendiente(pid, "espera")


def test_si_le_contestan_no_se_va(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    ev = db.pendiente(pid, "espera")
    juego.mensaje_jugador(db, pid, "hi, i'm here", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)  # contesta: la espera vieja se cancela
    assert db.uno("SELECT estado FROM eventos WHERE id = ?", ev["id"])["estado"] == "cancelado"
    nueva = db.pendiente(pid, "espera")
    assert nueva["wake_at"] > ev["wake_at"]
    # Y si la espera llegara igualmente con un mensaje del jugador detrás, no hace nada
    juego.mensaje_jugador(db, pid, "still there?", ahora=T0 + 60)
    n = len(llm.llamadas)
    juego.atender(db, nueva, llms, ahora=nueva["wake_at"])
    assert len(llm.llamadas) == n


def test_la_sesion_tiene_tope(entorno, monkeypatch):
    db, llm, llms = entorno
    monkeypatch.setattr(juego, "SESION_CERRAR", (2, 9999))
    monkeypatch.setattr(juego, "SESION_FORZAR", (3, 9999))
    pid = _crear(db, llms)  # turno 1 de la sesión
    vistos = []
    real = llm.__class__.__call__

    def mirar(self, mensajes, esquema, **kw):
        if "mensajes" in esquema["properties"]:
            vistos.append((mensajes[1]["content"], esquema["properties"]["siguiente_despertar"]))
        return real(self, mensajes, esquema, **kw)

    monkeypatch.setattr(llm.__class__, "__call__", mirar)
    for i, t in enumerate((10, 20, 30)):
        juego.mensaje_jugador(db, pid, f"msg {i}", ahora=T0 + t)
        juego.atender(db, _siguiente(db, T0 + t + 2), llms, ahora=T0 + t + 2)
    (t2, d2), (t3, d3), (t4, d4) = vistos
    assert "long enough" not in t2 and "anyOf" in d2          # turno 2: normal
    assert "long enough" in t3 and "anyOf" in d3              # turno 3: que cierre
    assert "You have to leave now" in t4 and "anyOf" not in d4  # turno 4: obligado (el esquema no deja null)


def test_irse_con_eleccion_tira_los_dados_y_el_director_cuenta_que_paso(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    juego.mensaje_jugador(db, pid, "go for the raft", ahora=T0 + 30)
    llm.turnos.append(_se_va(60, {"que": "build the raft from the display cases", "riesgo": "alto"}))
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33, rng=random.Random(2))
    vuelta = db.pendiente(pid, "despertar")
    payload = json.loads(vuelta["payload_json"])
    assert payload["eleccion"]["riesgo"] == "alto" and payload["eleccion"]["resultado"] in ("exito", "parcial", "fallo")
    juego.atender(db, _siguiente(db, vuelta["wake_at"]), llms, ahora=vuelta["wake_at"])
    resolver = next(x for x in llm.llamadas if x.nombre == "resolver")
    assert "build the raft" in resolver.mensajes[1]["content"] and resolver.pensar
    assert "While you were away:" in llm.llamadas[-1].mensajes[1]["content"]
    e = db.partida(pid)["estado_mundo"]
    assert e["en_comunicador"] is True and e["turnos_sesion"] == 1  # sesión nueva


def test_partida_antigua_sin_guia_la_prepara_al_volver(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    p = db.partida(pid)
    p["memoria"].pop("guia")
    db.guardar_partida(pid, memoria=p["memoria"])
    llm.turnos.append(_se_va(30))
    juego.mensaje_jugador(db, pid, "ok", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    vuelta = db.pendiente(pid, "despertar")
    antes = len(llm.llamadas)
    juego.atender(db, _siguiente(db, vuelta["wake_at"]), llms, ahora=vuelta["wake_at"])
    nombres = [x.nombre for x in llm.llamadas[antes:]]
    assert nombres.index("preparar") < nombres.index("resolver")
    assert "goes on from here" in llm.llamadas[antes].mensajes[1]["content"]
    assert db.partida(pid)["memoria"]["guia"]


def test_las_rafagas_no_se_mezclan(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    llm.turnos.append({"mensajes": [{"texto": "one", "retraso_seg": 0}, {"texto": "two", "retraso_seg": 300}],
                       "siguiente_despertar": None})
    juego.mensaje_jugador(db, pid, "hey", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    # un suceso llega cuando «two» aún no ha salido: lo suyo va detrás
    db.nuevo_evento(pid, "suceso", T0 + 60, {"texto": "a wave hits the wall"})
    llm.turnos.append({"mensajes": [{"texto": "three", "retraso_seg": 0}], "siguiente_despertar": None})
    juego.atender(db, _siguiente(db, T0 + 60), llms, ahora=T0 + 60)
    filas = db.q("SELECT texto FROM mensajes WHERE partida_id = ? AND autor = 'personaje' ORDER BY enviado_at, id", pid)
    assert [f["texto"] for f in filas][-3:] == ["one", "two", "three"]


def test_como_mucho_dos_mensajes():
    esq = esquemas.respuesta_personaje([], [])
    assert esq["properties"]["mensajes"]["maxItems"] == 2
    assert "opciones" not in esq["properties"] and "eleccion" in esq["properties"]


def test_soltar_el_modelo_cuando_no_hay_nada(entorno):
    import asyncio

    from vps import motor as motor_mod
    db, llm, llms = entorno
    pid = _crear(db, llms)
    assert not juego.nada_pronto(db, T0 + 10, 300)  # está en el comunicador: el jugador puede escribir ya
    llm.turnos.append(_se_va(40))
    juego.mensaje_jugador(db, pid, "ok go", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    assert juego.nada_pronto(db, T0 + 40, 300)          # vuelve en 40 min
    assert not juego.nada_pronto(db, T0 + 40, 60 * 60)  # pero dentro de una hora sí hay algo

    sueltos = []
    llm.soltar = lambda: sueltos.append(1) or {"descargados": ["*/qwen4"]}
    m = motor_mod.Motor(db, llms)
    db.x("UPDATE eventos SET estado = 'cancelado' WHERE estado = 'pendiente' AND tipo != 'despertar'")
    asyncio.run(m._soltar_si_nada())
    assert sueltos == [1]


def test_abandono_ausencias_mas_largas_y_final(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    llm.turnos.append(_se_va(40))
    juego.mensaje_jugador(db, pid, "go", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    esperas = []
    for vuelta in range(1, juego.ABANDONO_FINAL):
        ev = db.pendiente(pid, "despertar")
        esperas.append(ev["wake_at"])
        llm.turnos.append(_se_va(40))  # vuelve, nadie le ha escrito, y se va otra vez
        juego.atender(db, _siguiente(db, ev["wake_at"]), llms, ahora=ev["wake_at"])
        assert db.partida(pid)["estado_mundo"]["vueltas_sin_respuesta"] == vuelta
    # La segunda ausencia ya es de 3 h como poco (pidió 40 min)
    ev = db.pendiente(pid, "despertar")
    assert ev["wake_at"] - esperas[-1] >= 179 * 60
    # A la tercera vuelta sin nada: el Director decide el final y el personaje lo vive
    juego.atender(db, _siguiente(db, ev["wake_at"]), llms, ahora=ev["wake_at"])
    assert any(x.nombre == "final_abandono" for x in llm.llamadas)
    e = db.partida(pid)["estado_mundo"]
    assert e["final"]["abandono"] and not db.pendiente(pid, "despertar")
    fin = _siguiente(db, ev["wake_at"] + 1)
    assert fin["tipo"] == "final"
    llm.turnos.append({"mensajes": [{"texto": "a boat. finally.", "retraso_seg": 0}], "siguiente_despertar": None})
    juego.atender(db, fin, llms, ahora=ev["wake_at"] + 1)
    assert db.partida(pid)["estado"] == "terminada"


def test_si_escribe_la_cuenta_vuelve_a_cero(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    llm.turnos.append(_se_va(40))
    juego.mensaje_jugador(db, pid, "go", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    ev = db.pendiente(pid, "despertar")
    juego.atender(db, _siguiente(db, ev["wake_at"]), llms, ahora=ev["wake_at"])  # vuelve sin nada: 1
    assert db.partida(pid)["estado_mundo"]["vueltas_sin_respuesta"] == 1
    juego.mensaje_jugador(db, pid, "sorry, here", ahora=ev["wake_at"] + 60)
    juego.atender(db, _siguiente(db, ev["wake_at"] + 62), llms, ahora=ev["wake_at"] + 62)
    assert db.partida(pid)["estado_mundo"]["vueltas_sin_respuesta"] == 0


def test_al_irse_no_pregunta(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    pregunta = _se_va()
    pregunta["mensajes"] = [{"texto": "what would you do first?", "retraso_seg": 0}]
    llm.turnos += [pregunta, _se_va()]
    juego.mensaje_jugador(db, pid, "free them first", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    assert "they can't answer until you're back" in llm.llamadas[-1].mensajes[1]["content"]
    ultimo = db.q("SELECT texto FROM mensajes WHERE partida_id = ? AND autor = 'personaje' ORDER BY id", pid)[-1]
    assert ultimo["texto"] == "going now"


def test_decision_planteada_no_se_repite(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    llm.turnos.append({"mensajes": [{"texto": "transmitter or the crew. i lean crew.", "retraso_seg": 0}],
                       "siguiente_despertar": None, "decision_planteada": True})
    juego.mensaje_jugador(db, pid, "hi", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    assert db.partida(pid)["memoria"]["guia"]["planteada"] is True
    juego.mensaje_jugador(db, pid, "crew first", ahora=T0 + 60)
    juego.atender(db, _siguiente(db, T0 + 63), llms, ahora=T0 + 63)
    texto_ = llm.llamadas[-1].mensajes[1]["content"]
    assert "you already put it to them" in texto_ and "# The decision ahead" not in texto_


def test_despedida_contesta_una_vez(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    llm.turnos.append(_se_va(60, {"que": "wade to the transmitter", "riesgo": "medio"}))
    juego.mensaje_jugador(db, pid, "ok", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33, rng=random.Random(1))
    antes = json.loads(db.pendiente(pid, "despertar")["payload_json"])
    # Le escribe nada más irse: contesta y se va, con la misma elección y sus dados
    juego.mensaje_jugador(db, pid, "wait, crew first?", ahora=T0 + 60)
    ev = _siguiente(db, T0 + 62)
    assert ev["tipo"] == "respuesta" and json.loads(ev["payload_json"])["despedida"]
    llm.turnos.append(_se_va(60, {"que": "wade to the transmitter", "riesgo": "medio"}))
    juego.atender(db, ev, llms, ahora=T0 + 62, rng=random.Random(99))
    assert "before you went they wrote" in llm.llamadas[-1].mensajes[1]["content"]
    despues = db.q("SELECT payload_json FROM eventos WHERE partida_id = ? AND tipo = 'despertar' "
                   "AND estado = 'pendiente'", pid)
    assert len(despues) == 1 and json.loads(despues[0]["payload_json"])["eleccion"] == antes["eleccion"]
    assert not db.no_leidos(pid)
    # Una sola vez: lo siguiente lo lee al volver
    juego.mensaje_jugador(db, pid, "hello?", ahora=T0 + 70)
    assert db.pendiente(pid, "respuesta") is None


def test_despedida_pasado_el_plazo_no(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    llm.turnos.append(_se_va(60))
    juego.mensaje_jugador(db, pid, "ok", ahora=T0 + 30)
    juego.atender(db, _siguiente(db, T0 + 33), llms, ahora=T0 + 33)
    juego.mensaje_jugador(db, pid, "late", ahora=T0 + 33 + juego.DESPEDIDA + 30)
    assert db.pendiente(pid, "respuesta") is None


def test_esquema_con_decision_planteada():
    assert "decision_planteada" in esquemas.respuesta_personaje([], [], decision=True)["properties"]
    assert "decision_planteada" not in esquemas.respuesta_personaje([], [])["properties"]
