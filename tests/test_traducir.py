"""Partidas en español: la historia va en inglés por dentro; lo que lee el jugador se traduce (en el PC)."""

import json
import random

from tests.test_juego import T0, Falso, _siguiente
from vps import juego
from vps.db import DB


def _entorno(tmp_path, idioma="es"):
    db = DB(tmp_path / "a.db")
    llm = Falso()
    llamadas = []

    def traductor(textos, contexto, quien=""):
        llamadas.append({"textos": textos, "contexto": contexto, "quien": quien})
        return ["ES " + t for t in textos]

    llms = {"rapida": llm, "fondo": llm, "traductor": traductor}
    u = db.usuario("koba")
    pid = db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True, "duracion_min_dias": 5,
                                     "duracion_max_dias": 10, "idioma": idioma})
    juego.atender(db, _siguiente(db, T0), llms, ahora=T0, rng=random.Random(1))
    return db, llm, llms, pid, llamadas


def test_en_espanol_se_traduce_y_el_modelo_ve_el_original(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path)
    primero = db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'personaje'", pid)[0]
    assert primero["texto"].startswith("ES ") and primero["original"] and not primero["original"].startswith("ES ")
    llm.turnos.append({"mensajes": [{"texto": "found a rope", "retraso_seg": 0}], "siguiente_despertar": None})
    juego.mensaje_jugador(db, pid, "¿qué tienes?", ahora=T0 + 60)
    juego.atender(db, _siguiente(db, T0 + 62), llms, ahora=T0 + 62)
    prompt = llm.llamadas[-1].mensajes[1]["content"]
    assert primero["original"] in prompt and "ES " not in prompt  # el modelo solo ve inglés
    assert "¿qué tienes?" in prompt                               # lo del jugador, tal cual
    assert llamadas[-1]["textos"] == ["found a rope"]
    assert any("¿qué tienes?" in c for c in llamadas[-1]["contexto"])  # contexto para el traductor
    ultimo = db.q("SELECT * FROM mensajes WHERE partida_id = ? ORDER BY id DESC LIMIT 1", pid)[0]
    assert (ultimo["texto"], ultimo["original"]) == ("ES found a rope", "found a rope")


def test_el_mensaje_de_respaldo_tambien(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path)
    llm.turnos.append({"mensajes": [{"texto": "going for water", "retraso_seg": 0}],
                       "siguiente_despertar": {"en_minutos": 30, "motivo": "water", "mensaje_respaldo": "back. wet."}})
    juego.mensaje_jugador(db, pid, "ve", ahora=T0 + 60)
    juego.atender(db, _siguiente(db, T0 + 62), llms, ahora=T0 + 62)
    assert llamadas[-1]["textos"] == ["going for water", "back. wet."]
    ev = db.pendiente(pid, "despertar")
    assert json.loads(ev["payload_json"])["mensaje_respaldo_traducido"] == "ES back. wet."
    assert juego.respaldo(db, ev, ev["wake_at"]) == "mensaje de respaldo"  # sin PC
    ultimo = db.q("SELECT * FROM mensajes WHERE partida_id = ? ORDER BY id DESC LIMIT 1", pid)[0]
    assert (ultimo["texto"], ultimo["original"]) == ("ES back. wet.", "back. wet.")


def test_en_ingles_no_se_traduce(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path, idioma="en")
    assert llamadas == []
    assert all(m["original"] is None for m in db.q("SELECT * FROM mensajes WHERE partida_id = ?", pid))
