"""Lógica del juego en el orquestador: qué hace cada evento de la cola.

- biblia: genera la historia (Director) y el primer mensaje (Personaje).
- respuesta: el jugador ha escrito y el personaje está en el comunicador.
- despertar: el personaje vuelve al comunicador y lee lo que se le escribió.
- suceso: algo que el Director decidió que pase en el mundo.
- director: revisión cada N turnos del personaje.

El reloj de la historia va en tiempo real: la hora del mundo es la hora real más un desfase fijo que se decide al
crear la partida (para que empiece a la hora que dijo el Director). Las llamadas al modelo las hace el worker del PC;
si no está disponible, lanzan NoDisponible y la cola reintenta más tarde.
"""

from __future__ import annotations

import json
import logging
import random
import time
from typing import Callable

from comun import biblia, dados, director, personaje, prompts, tablas
from vps.db import DB

log = logging.getLogger("juego")

TURNOS_POR_REVISION = 10   # el Director revisa cada tantos turnos del personaje
MENSAJES_CONTEXTO = 80     # mensajes que se cargan de la base de datos para el contexto
RETRASO_MAX = 600          # segundos como mucho entre dos mensajes seguidos del personaje


# --- reloj -------------------------------------------------------------------------------------------------------

def _hhmm(ts: float) -> str:
    t = time.gmtime(ts)
    return f"{t.tm_hour:02d}:{t.tm_min:02d}"


def desfase_inicial(hora_mundo: str, ahora: float) -> float:
    """Segundos a sumar a la hora real para que ahora sea `hora_mundo` (la historia «vive» en UTC + desfase)."""
    h, m = (int(x) for x in hora_mundo.split(":"))
    medianoche = ahora - ahora % 86400
    return medianoche + h * 3600 + m * 60 - ahora


def sincronizar(partida: dict, ahora: float):
    e = partida["estado"]
    t = ahora + e["desfase_seg"]
    e["hora_mundo"] = _hhmm(t)
    e["dia_partida"] = int(t // 86400 - e["inicio_mundo_seg"] // 86400) + 1
    if e.get("en_comunicador"):
        e["minutos_en_comunicador"] = int((ahora - e.get("en_comunicador_desde", ahora)) // 60)


# --- cargar y guardar ----------------------------------------------------------------------------------------------

def cargar(db: DB, pid: int) -> dict:
    p = db.partida(pid)
    filas = db.q("SELECT * FROM (SELECT * FROM mensajes WHERE partida_id = ? AND autor != 'sistema' "
                 "ORDER BY id DESC LIMIT ?) ORDER BY id", pid, MENSAJES_CONTEXTO)
    desfase = (p["estado_mundo"] or {}).get("desfase_seg", 0)
    return {"id": pid, "idioma": p["idioma"], "biblia": p["biblia"], "estado": p["estado_mundo"],
            "memoria": p["memoria"], "brief": p["brief"],
            "conversacion": [{"autor": f["autor"], "texto": f["texto"], "hora": _hhmm(f["enviado_at"] + desfase)}
                             for f in filas]}


def guardar(db: DB, partida: dict):
    db.guardar_partida(partida["id"], biblia=partida["biblia"], estado_mundo=partida["estado"],
                       memoria=partida["memoria"])


# --- turnos del personaje -----------------------------------------------------------------------------------------

def turno_personaje(db: DB, llm: Callable, partida: dict, suceso: str, ahora: float, rng: random.Random) -> dict:
    """Pide un turno, guarda los mensajes con su retraso, tira los dados y programa la vuelta si se va."""
    idioma = partida["idioma"]
    tx = prompts.textos(idioma)
    e = partida["estado"]
    if e.get("dados_pendientes"):
        suceso = e.pop("dados_pendientes") + "\n\n" + suceso
    antes = len(partida["conversacion"])
    r = personaje.turno(llm, partida, suceso, idioma)
    if not r.datos:
        raise RuntimeError("el personaje no devolvió nada")
    # Mensajes: cada uno llega cuando toca según su retraso, contado desde que termina la generación
    t = max(ahora, time.time())
    for msg, entrada in zip(r.datos.get("mensajes", []), partida["conversacion"][antes:]):
        t += min(msg.get("retraso_seg", 0), RETRASO_MAX)
        db.mensaje(partida["id"], "personaje", entrada["texto"], enviado_at=t)
    # Dados: el resultado se le da en el siguiente turno
    acc = r.datos.get("accion")
    if acc:
        res = dados.tirar(acc["riesgo"], rng)
        db.x("INSERT INTO tiradas (partida_id, accion, riesgo, resultado, at) VALUES (?, ?, ?, ?, ?)",
             partida["id"], acc["descripcion"], acc["riesgo"], res, ahora)
        e["dados_pendientes"] = prompts.t(tx["dados"], accion=acc["descripcion"], resultado=tx[f"dados_{res}"])
    # Se va: vuelve dentro de en_minutos (contados desde su último mensaje)
    despertar = r.datos.get("siguiente_despertar")
    if despertar:
        db.nuevo_evento(partida["id"], "despertar", t + despertar["en_minutos"] * 60, despertar)
    # Revisión del Director cada N turnos
    e["turnos_desde_director"] = e.get("turnos_desde_director", 0) + 1
    if e["turnos_desde_director"] >= TURNOS_POR_REVISION and not db.pendiente(partida["id"], "director"):
        db.nuevo_evento(partida["id"], "director", ahora)
        e["turnos_desde_director"] = 0
    if r.avisos:
        log.info("partida %s: %s", partida["id"], "; ".join(r.avisos))
    return r.datos


def _texto_jugador(filas) -> str:
    return "\n".join(f"- {f['texto']}" for f in filas)


# --- eventos -------------------------------------------------------------------------------------------------------

def atender(db: DB, evento, llms: dict[str, Callable], ahora: float | None = None, rng: random.Random | None = None):
    """Ejecuta un evento. llms: {"rapida": ..., "fondo": ...}. Puede lanzar NoDisponible (se reintenta)."""
    ahora = ahora or time.time()
    rng = rng or random.Random()
    pid = evento["partida_id"]
    tipo = evento["tipo"]
    payload = json.loads(evento["payload_json"] or "{}")
    if tipo == "biblia":
        return crear_historia(db, pid, llms["fondo"], ahora, rng)
    p = db.partida(pid)
    if p is None or p["estado"] != "activa":
        return
    partida = cargar(db, pid)
    sincronizar(partida, ahora)
    tx = prompts.textos(partida["idioma"])
    e = partida["estado"]

    if tipo == "respuesta":
        filas = db.no_leidos(pid)
        if not filas or not e.get("en_comunicador"):
            return  # ya contestó, o se fue: lo leerá al volver
        turno_personaje(db, llms["rapida"], partida, prompts.t(tx["jugador"], mensajes=_texto_jugador(filas)),
                        ahora, rng)
        db.marcar_leidos([f["id"] for f in filas])

    elif tipo == "despertar":
        filas = db.no_leidos(pid)
        pend = (prompts.t(tx["vuelta_con_mensajes"], mensajes=_texto_jugador(filas)) if filas
                else tx["vuelta_sin_mensajes"])
        suceso = prompts.t(tx["vuelta"], minutos=payload.get("en_minutos", "?"), motivo=payload.get("motivo", ""),
                           pendientes=pend)
        for s in e.pop("sucesos_pendientes", []):
            suceso = prompts.t(tx["sucesos_mientras"], texto=s) + "\n\n" + suceso
        e["en_comunicador"], e["en_comunicador_desde"], e["minutos_en_comunicador"] = True, ahora, 0
        turno_personaje(db, llms["fondo"], partida, suceso, ahora, rng)
        db.marcar_leidos([f["id"] for f in filas])

    elif tipo == "suceso":
        texto = payload["texto"]
        if not e.get("en_comunicador"):
            e.setdefault("sucesos_pendientes", []).append(texto)
        else:
            filas = db.no_leidos(pid)
            suceso = prompts.t(tx["suceso_mundo"], texto=texto)
            if filas:
                suceso += "\n\n" + prompts.t(tx["jugador"], mensajes=_texto_jugador(filas))
            turno_personaje(db, llms["fondo"], partida, suceso, ahora, rng)
            db.marcar_leidos([f["id"] for f in filas])

    elif tipo == "director":
        ev = director.revisar(llms["fondo"], partida, partida["idioma"])
        if ev and ev.get("visible_para_personaje"):
            db.nuevo_evento(pid, "suceso", ahora + ev.get("cuando_minutos", 0) * 60, {"texto": ev["texto"]})
        elif ev:  # algo que pasa sin que el personaje lo note: queda como nota del Director
            m = partida["memoria"]
            m["notas_director"] = (m.get("notas_director", []) + [f"(world, unseen) {ev['texto']}"])[-director.NOTAS_GUARDADAS:]

    guardar(db, partida)
    # Si el jugador escribió mientras se generaba y sigue en el comunicador, toca contestar otra vez
    if partida["estado"].get("en_comunicador") and db.no_leidos(pid) and not db.pendiente(pid, "respuesta"):
        db.nuevo_evento(pid, "respuesta", ahora)


def crear_historia(db: DB, pid: int, llm: Callable, ahora: float, rng: random.Random):
    p = db.partida(pid)
    if p is None or p["estado"] != "creando":
        return
    idioma = p["idioma"]
    t = tablas.cargar(idioma)
    semilla = tablas.semilla(rng, t)
    brief = tablas.Brief(**p["brief"])
    partida = biblia.generar(llm, semilla, brief, idioma, primer_mensaje=False)
    e = partida["estado"]
    e["desfase_seg"] = desfase_inicial(e["hora_mundo"], ahora)
    e["inicio_mundo_seg"] = ahora + e["desfase_seg"]
    e["en_comunicador_desde"] = ahora
    db.guardar_partida(pid, titulo=partida["biblia"]["titulo"], biblia=partida["biblia"],
                       estado_mundo=e, memoria=partida["memoria"], revision=partida["revision"])
    partida = cargar(db, pid)
    sincronizar(partida, ahora)
    turno_personaje(db, llm, partida, prompts.textos(idioma)["primer_mensaje"], ahora, rng)
    guardar(db, partida)
    db.guardar_partida(pid, estado="activa")  # activa cuando ya tiene su primer mensaje


# --- lo que hace el jugador ----------------------------------------------------------------------------------------

def mensaje_jugador(db: DB, pid: int, texto: str, ahora: float | None = None) -> int:
    ahora = ahora or time.time()
    mid = db.mensaje(pid, "jugador", texto, enviado_at=ahora)
    p = db.partida(pid)
    if p["estado"] == "activa" and (p["estado_mundo"] or {}).get("en_comunicador") \
            and not db.pendiente(pid, "respuesta"):
        db.nuevo_evento(pid, "respuesta", ahora + 2)  # 2 s: si manda varios seguidos, los lee juntos
    return mid
