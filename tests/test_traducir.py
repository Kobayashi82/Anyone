"""Los mensajes del personaje se guardan en inglés (lo que ve el modelo) y en español (lo que lee el jugador si
tiene la web en español). La historia va siempre en inglés por dentro."""

import json
import random

from tests.test_juego import T0, Falso, _siguiente
from vps import juego, servidor
from vps.db import DB


def _entorno(tmp_path, traduce=True):
    db = DB(tmp_path / "a.db")
    llm = Falso()
    llamadas = []

    def traductor(textos, contexto, quien=""):
        llamadas.append({"textos": textos, "contexto": contexto, "quien": quien})
        if not traduce:
            raise OSError("PC apagado")
        return ["ES " + t for t in textos]

    llms = {"rapida": llm, "fondo": llm, "traductor": traductor}
    u = db.usuario("koba")
    pid = db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True, "duracion_min_dias": 5,
                                     "duracion_max_dias": 10})
    juego.atender(db, _siguiente(db, T0), llms, ahora=T0, rng=random.Random(1))
    return db, llm, llms, pid, llamadas


def test_cada_mensaje_en_los_dos_idiomas(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path)
    primero = db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'personaje'", pid)[0]
    assert primero["texto_es"] == "ES " + primero["texto"]
    llm.turnos.append({"mensajes": [{"texto": "found a rope", "retraso_seg": 0}], "siguiente_despertar": None})
    juego.mensaje_jugador(db, pid, "¿qué tienes?", ahora=T0 + 60)
    juego.atender(db, _siguiente(db, T0 + 62), llms, ahora=T0 + 62)
    prompt = llm.llamadas[-1].mensajes[1]["content"]
    assert primero["texto"] in prompt and "ES " not in prompt  # el modelo solo ve inglés
    assert "¿qué tienes?" in prompt                           # lo del jugador, tal cual
    assert llamadas[-1]["textos"] == ["found a rope"]
    assert any("¿qué tienes?" in c for c in llamadas[-1]["contexto"])
    ultimo = db.q("SELECT * FROM mensajes WHERE partida_id = ? ORDER BY id DESC LIMIT 1", pid)[0]
    assert (ultimo["texto"], ultimo["texto_es"]) == ("found a rope", "ES found a rope")
    # La página recibe los dos
    p = db.partida(pid)
    m = servidor.estado_partida(db, p, T0 + 9999)["mensajes"][-1]
    assert (m["texto"], m["texto_es"]) == ("found a rope", "ES found a rope")


def test_el_mensaje_de_respaldo_tambien(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path)
    llm.turnos.append({"mensajes": [{"texto": "going for water", "retraso_seg": 0}],
                       "siguiente_despertar": {"en_minutos": 30, "motivo": "water", "mensaje_respaldo": "back. wet."}})
    juego.mensaje_jugador(db, pid, "ve", ahora=T0 + 60)
    juego.atender(db, _siguiente(db, T0 + 62), llms, ahora=T0 + 62)
    assert llamadas[-1]["textos"] == ["going for water", "back. wet."]
    ev = db.pendiente(pid, "despertar")
    assert json.loads(ev["payload_json"])["mensaje_respaldo_es"] == "ES back. wet."
    assert juego.respaldo(db, ev, ev["wake_at"]) == "mensaje de respaldo"  # sin PC
    ultimo = db.q("SELECT * FROM mensajes WHERE partida_id = ? ORDER BY id DESC LIMIT 1", pid)[0]
    assert (ultimo["texto"], ultimo["texto_es"]) == ("back. wet.", "ES back. wet.")


def test_sin_traductor_sigue_y_se_traduce_luego(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path, traduce=False)
    assert llamadas  # lo intentó
    sin = db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'personaje'", pid)
    assert sin and all(m["texto_es"] is None for m in sin)  # el turno no se ha perdido
    ev = db.pendiente(pid, "traducir")
    assert ev is not None
    juego.atender(db, ev, {**llms, "traductor": lambda textos, contexto, quien="": ["ES " + t for t in textos]},
                  ahora=T0 + 5)
    assert all(m["texto_es"] for m in db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'personaje'", pid))


def test_partidas_antiguas_al_volver_el_pc(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path)
    db.x("UPDATE mensajes SET texto_es = NULL")
    db.x("UPDATE eventos SET estado = 'hecho' WHERE tipo = 'traducir'")
    db.guardar_partida(pid, estado="terminada")
    juego.al_volver_el_pc(db, T0 + 10)
    ev = db.pendiente(pid, "traducir")
    juego.atender(db, ev, llms, ahora=T0 + 10)  # también terminadas
    assert all(m["texto_es"] for m in db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'personaje'", pid))


def test_partida_larga_por_tandas(tmp_path):
    db, llm, llms, pid, llamadas = _entorno(tmp_path)
    for i in range(juego.TRADUCIR_TANDA + 5):
        db.mensaje(pid, "personaje", f"line {i}", T0 + 1 + i)
    db.x("UPDATE mensajes SET texto_es = NULL")
    db.x("UPDATE eventos SET estado = 'hecho' WHERE tipo = 'traducir'")
    juego.al_volver_el_pc(db, T0 + 100)
    for _ in range(3):
        ev = db.siguiente_evento(T0 + 100)
        if ev is None or ev["tipo"] != "traducir":
            break
        db.x("UPDATE eventos SET estado = 'haciendo' WHERE id = ?", ev["id"])  # como el motor
        juego.atender(db, ev, llms, ahora=T0 + 100)
        db.x("UPDATE eventos SET estado = 'hecho' WHERE id = ?", ev["id"])
    assert all(m["texto_es"] for m in db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'personaje'", pid))


def test_migracion_desde_original(tmp_path):
    """La columna «original» (texto = español, original = inglés) se usó una hora el 9-dic: pasa a texto/texto_es."""
    import sqlite3
    ruta = tmp_path / "v.db"
    db = DB(ruta)
    u = db.usuario("koba")
    pid = db.nueva_partida(u["id"], {"texto": ""})
    db.x("INSERT INTO mensajes (partida_id, autor, texto, original, creado_at, enviado_at) "
         "VALUES (?, 'personaje', 'hola', 'hello', 0, 0)", pid)
    c = sqlite3.connect(ruta)
    c.execute("ALTER TABLE mensajes DROP COLUMN texto_es")
    c.commit()
    c.close()
    db = DB(ruta)
    f = db.q("SELECT texto, texto_es FROM mensajes")[0]
    assert (f["texto"], f["texto_es"]) == ("hello", "hola")
