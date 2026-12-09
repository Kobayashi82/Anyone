"""Fase 3: el Director completo. Reglas de la historia (reloj, finales, muerte con aviso, tensión, heridas), lo que
aplica de su revisión, el final vivido por el personaje, el resumen acumulado y continuar una historia."""

import json
import random

from comun import director, esquemas, reglas
from tests.falso import ejemplo
from tests.test_juego import T0, _crear, _siguiente, entorno  # noqa: F401 (fixture)
from vps import juego


def _partida(dia=1, salud=80, puede_morir=True, **estado):
    e = {"dia_partida": dia, "salud": salud, "heridas": [], "tension": 2, "objetivo_tramo": "x"}
    e.update(estado)
    return {"biblia": {"brief": {"duracion_min_dias": 5, "duracion_max_dias": 10, "puede_morir": puede_morir},
                       "tipos_final": ["rescate", "final_abierto"], "secretos": [
                           {"id": "s1", "vago": "someone was here", "concretado": None, "revelado": False}]},
            "estado": e,
            "memoria": {"hechos": [], "hilos_abiertos": [{"id": "h1", "texto": "smoke"}],
                        "semillas": [{"id": "p1", "texto": "a wreck", "usada": False}]}}


# --- reglas -------------------------------------------------------------------------------------------------------

def test_reloj_y_finales():
    assert reglas.fase(_partida(dia=2)) == "antes" and reglas.finales_permitidos(_partida(dia=2)) == []
    assert reglas.fase(_partida(dia=5)) == "entre"
    assert reglas.finales_permitidos(_partida(dia=5)) == ["rescate", "final_abierto"]  # sin aviso, sin muerte
    assert reglas.fase(_partida(dia=11)) == "pasado" and not reglas.final_obligado(_partida(dia=11))
    assert reglas.fase(_partida(dia=13)) == "obligado" and reglas.final_obligado(_partida(dia=13))
    assert reglas.finales_permitidos(_partida(dia=6, final={"tipo": "rescate"})) == []
    assert reglas.validar_final(_partida(dia=2), {"tipo": "rescate"})  # pronto
    assert reglas.validar_final(_partida(dia=6), {"tipo": "rescate"}) is None
    assert reglas.validar_final(_partida(dia=6), {"tipo": "muerte"})  # sin avisar antes


def test_la_muerte_avisa_antes():
    p = _partida(dia=6, salud=30)
    p["estado"]["salud"] = 0  # un golpe de golpe: no muere, entra en peligro
    assert reglas.tras_turno(p) == "peligro" and p["estado"]["salud"] == 1
    for _ in range(reglas.TURNOS_AVISO):
        assert reglas.tras_turno(p) is None
    assert "muerte" in reglas.finales_permitidos(p)
    p["estado"]["salud"] = 0
    assert reglas.tras_turno(p) == "muerte" and p["estado"]["muriendo"]
    assert reglas.finales_permitidos(p) == ["muerte"] and reglas.final_obligado(p)
    # si mejora, sale del peligro y el aviso vuelve a empezar
    q = _partida(dia=6, salud=20, en_peligro=True, peligro_turnos=5)
    q["estado"]["salud"] = 60
    assert reglas.tras_turno(q) is None and not q["estado"].get("en_peligro")


def test_sin_muerte_si_el_brief_no_la_permite_ni_antes_de_tiempo_salvo_mala_decision():
    p = _partida(dia=6, salud=0, puede_morir=False, en_peligro=True, peligro_turnos=9)
    assert reglas.tras_turno(p) is None and p["estado"]["salud"] == 1
    assert "muerte" not in reglas.tipos_final(p)
    antes = _partida(dia=2, salud=0, en_peligro=True, peligro_turnos=9)
    assert reglas.tras_turno(antes) is None and antes["estado"]["salud"] == 1
    mala = _partida(dia=2, salud=0, en_peligro=True, peligro_turnos=9,
                    ultima_tirada={"riesgo": "alto", "resultado": "fallo"})
    assert reglas.tras_turno(mala) == "muerte"


def test_heridas_que_empeoran_quitan_salud():
    e = {"salud": 50, "heridas": [{"tipo": "cut", "efecto": "x", "tendencia": "empeora"}]}
    reglas.drenar(e, 0)
    reglas.drenar(e, 43200)  # medio día del mundo
    assert e["salud"] == 50 - reglas.DRENAJE_DIA // 2
    reglas.evolucionar_heridas(e, [{"tipo": "cut", "tendencia": "mejora", "efecto": "healing"}])
    assert e["heridas"][0]["efecto"] == "healing"
    reglas.drenar(e, 86400 * 3)
    assert e["salud"] == 50 - reglas.DRENAJE_DIA // 2
    reglas.evolucionar_heridas(e, [{"tipo": "cut", "tendencia": "curada", "efecto": "gone"}])
    assert e["heridas"] == []


def test_control_de_tension():
    assert reglas.obligacion(_partida(tensiones=[3, 1, 0])) == "complicar"
    assert reglas.obligacion(_partida(tensiones=[4, 5, 4])) == "respiro"
    assert reglas.obligacion(_partida(tensiones=[2, 3], dias_sin_evento=2)) == "complicar"
    assert reglas.obligacion(_partida(tensiones=[2, 3])) is None


# --- el esquema y lo que aplica -----------------------------------------------------------------------------------

def test_esquema_del_director_segun_las_reglas():
    pronto = director.esquema(_partida(dia=1))
    assert "final" not in pronto["properties"]
    assert pronto["properties"]["secretos_concretados"]["maxItems"] == 0  # el primer día, nada de secretos
    entre = director.esquema(_partida(dia=6))
    assert "anyOf" in entre["properties"]["final"]
    obligado = director.esquema(_partida(dia=13, tensiones=[0, 1]))
    assert obligado["properties"]["final"]["type"] == "object"
    assert obligado["properties"]["evento"]["type"] == "object"  # hay que complicar


def test_aplicar_la_revision():
    p = _partida(dia=6, heridas=[{"tipo": "ankle", "efecto": "slow"}])
    p["biblia"]["secretos"][0]["concretado"] = "a fisherman lived here"
    d = {"objetivo_tramo": "find the hut", "tension": 3, "semillas_usadas": ["p1"], "secretos_revelados": ["s1"],
         "heridas": [{"tipo": "ankle", "tendencia": "empeora", "efecto": "swollen, can't walk far"}],
         "evento": {"texto": "rain", "visible_para_personaje": True, "cuando_minutos": 0},
         "final": {"tipo": "rescate", "motivo": "the boat saw the fire", "escena": "a boat turns towards the beach"}}
    r = director.aplicar(p, d)
    e, m = p["estado"], p["memoria"]
    assert m["semillas"][0]["usada"] and p["biblia"]["secretos"][0]["revelado"]
    assert "a fisherman lived here" in m["hechos"]  # lo descubrió: ahora lo sabe el personaje
    assert e["heridas"][0]["tendencia"] == "empeora" and e["tensiones"] == [3]
    assert r["final"]["tipo"] == "rescate" and e["final"]["dia"] == 6
    # un final que el código no permite se descarta y queda anotado
    q = _partida(dia=2)
    assert director.aplicar(q, {"final": {"tipo": "rescate", "motivo": "x", "escena": "y"}})["final"] is None
    assert "final" not in q["estado"] and "rejected" in q["memoria"]["notas_director"][-1]


def test_revelar_solo_lo_concretado():
    esq = director.esquema(_partida(dia=6))
    assert esq["properties"]["secretos_revelados"]["maxItems"] == 0
    assert ejemplo(esq)  # el falso sabe rellenarlo


# --- en la partida ------------------------------------------------------------------------------------------------

def _forzar(db, pid, **estado):
    p = db.partida(pid)
    p["estado_mundo"].update(estado)
    db.guardar_partida(pid, estado_mundo=p["estado_mundo"])
    if estado.get("en_comunicador") is False:
        juego.cancelar_espera(db, pid)  # se ha ido: ya no espera respuesta


def test_final_decidido_y_vivido(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    ahora = T0 + 6 * 86400  # día 6 o 7: entre el mínimo (5) y el máximo (10)
    _forzar(db, pid, en_comunicador=False)
    db.nuevo_evento(pid, "despertar", ahora + 3600, {"en_minutos": 60, "motivo": "x", "mensaje_respaldo": "y"})
    db.nuevo_evento(pid, "director", ahora)
    real = llm.__class__.__call__

    def director_con_final(self, mensajes, esquema, *, pensar, nombre="x", **kw):
        r = real(self, mensajes, esquema, pensar=pensar, nombre=nombre, **kw)
        if nombre == "director":
            assert "final" in esquema["properties"]
            r.datos.update(evento=None, final={"tipo": "rescate", "motivo": "they saw the fire",
                                               "escena": "a fishing boat turns towards the beach"})
        return r
    llm.__class__.__call__ = director_con_final
    try:
        juego.atender(db, _siguiente(db, ahora), llms, ahora=ahora)
    finally:
        llm.__class__.__call__ = real
    assert not db.pendiente(pid, "despertar")  # lo programado sobra
    ev = _siguiente(db, ahora)
    assert ev["tipo"] == "final"
    llm.turnos.append({"mensajes": [{"texto": "THEY SEE ME", "retraso_seg": 0}],
                       "siguiente_despertar": {"en_minutos": 30, "motivo": "x", "mensaje_respaldo": "y"}})
    juego.atender(db, ev, llms, ahora=ahora + 5)
    assert "fishing boat" in llm.llamadas[-1].mensajes[1]["content"]
    p = db.partida(pid)
    assert p["estado"] == "terminada" and p["estado_mundo"]["finalizada"]
    assert db.q("SELECT texto FROM mensajes WHERE partida_id = ? ORDER BY enviado_at DESC LIMIT 1",
                pid)[0]["texto"] == "fin"
    assert db.siguiente_evento(ahora + 86400) is None  # ni siquiera vuelve: se acabó


def test_muerte_tras_el_aviso(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    ahora = T0 + 6 * 86400
    _forzar(db, pid, salud=20, en_peligro=True, peligro_turnos=reglas.TURNOS_AVISO, turnos_desde_director=0)
    juego.mensaje_jugador(db, pid, "hold on", ahora=ahora)
    llm.turnos.append({"mensajes": [{"texto": "cant", "retraso_seg": 0}], "cambios_estado": {"salud_cambio": -40},
                       "siguiente_despertar": None})
    juego.atender(db, _siguiente(db, ahora + 5), llms, ahora=ahora + 5)
    assert "health is critical" in llm.llamadas[-1].mensajes[1]["content"]  # lo nota
    e = db.partida(pid)["estado_mundo"]
    assert e["muriendo"] and e["salud"] == 0
    ev = _siguiente(db, ahora + 5)
    assert ev["tipo"] == "director"
    juego.atender(db, ev, llms, ahora=ahora + 10)
    esq = [c for c in llm.llamadas if c.nombre == "director"][-1]
    assert db.partida(pid)["estado_mundo"]["final"]["tipo"] == "muerte"
    assert "body has given out" in esq.mensajes[1]["content"]
    juego.atender(db, _siguiente(db, ahora + 10), llms, ahora=ahora + 10)
    assert "last messages" in llm.llamadas[-1].mensajes[1]["content"]
    assert db.partida(pid)["estado"] == "terminada"


def test_revision_en_los_momentos_clave(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    _forzar(db, pid, turnos_desde_director=1)
    juego.mensaje_jugador(db, pid, "careful", ahora=T0 + 10)
    llm.turnos.append({"mensajes": [{"texto": "ow", "retraso_seg": 0}],
                       "cambios_estado": {"heridas_nuevas": [{"tipo": "burn", "efecto": "hand hurts"}]},
                       "siguiente_despertar": None})
    juego.atender(db, _siguiente(db, T0 + 15), llms, ahora=T0 + 15)
    assert db.pendiente(pid, "director")


def test_resumen_acumulado(entorno, monkeypatch):
    db, llm, llms = entorno
    monkeypatch.setattr(juego, "RESUMEN_CADA", 4)
    pid = _crear(db, llms)
    for i in range(3):
        juego.mensaje_jugador(db, pid, f"msg {i}", ahora=T0 + 10 + i * 10)
        juego.atender(db, _siguiente(db, T0 + 12 + i * 10), llms, ahora=T0 + 12 + i * 10)
    ev = db.pendiente(pid, "resumen")
    assert ev and ev["prioridad"] == 5
    llm_resumen = llm.__class__.__call__

    def con_resumen(self, mensajes, esquema, *, pensar, nombre="x", **kw):
        r = llm_resumen(self, mensajes, esquema, pensar=pensar, nombre=nombre, **kw)
        if nombre == "resumen":
            assert "msg 2" in mensajes[1]["content"] and not pensar
            r.datos = {"resumen": "They met; she is on a ledge and asked for help three times."}
        return r
    llm.__class__.__call__ = con_resumen
    try:
        db.x("UPDATE eventos SET estado = 'cancelado' WHERE tipo = 'director'")
        juego.atender(db, _siguiente(db, T0 + 100), llms, ahora=T0 + 100)
    finally:
        llm.__class__.__call__ = llm_resumen
    m = db.partida(pid)["memoria"]
    assert m["resumen"].startswith("They met") and m["resumen_hasta"] > 0
    juego.mensaje_jugador(db, pid, "and now?", ahora=T0 + 200)
    juego.atender(db, _siguiente(db, T0 + 205), llms, ahora=T0 + 205)
    assert "asked for help three times" in llm.llamadas[-1].mensajes[1]["content"]


def test_continuar_la_historia(entorno):
    db, llm, llms = entorno
    pid = _crear(db, llms)
    p = db.partida(pid)
    p["estado_mundo"]["final"] = {"tipo": "rescate", "motivo": "m", "escena": "a boat came"}
    db.guardar_partida(pid, estado="terminada", estado_mundo=p["estado_mundo"])
    nueva = db.nueva_partida(p["usuario_id"], p["brief"], anterior=pid)
    juego.atender(db, _siguiente(db, T0 + 100), llms, ahora=T0 + 100, rng=random.Random(3))
    assert db.partida(nueva)["estado"] == "activa"
    premisa = [c for c in llm.llamadas if c.nombre == "premisa"][-1].mensajes[1]["content"]
    assert "continues an earlier one" in premisa and "a boat came" in premisa
    texto = juego.continuacion(db, pid, "en")
    assert json.loads(texto[texto.index("{"):])["ending"]["type"] == "rescate"


def test_esquema_final_cumple_json_schema():
    """Lo que el llama-server recibe es un esquema válido también en los casos raros."""
    esq = esquemas.revision_director([], [], finales=["muerte"], final_obligado=True, evento_obligado=True)
    d = ejemplo(esq)
    assert d["final"]["tipo"] == "muerte" and d["evento"]["texto"]
