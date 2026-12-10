"""Lógica del juego en el orquestador: qué hace cada evento de la cola.

- biblia: genera la historia (Director) y el primer mensaje (Personaje).
- respuesta: el jugador ha escrito y el personaje está en el comunicador.
- despertar: el personaje vuelve al comunicador y lee lo que le llegó (también tras un corte de señal).
- suceso: algo que el Director decidió que pase en el mundo.
- espera: nadie le contesta desde su último mensaje: se va a hacer algo y volverá a mirar.
- director: revisión cada N turnos del personaje y en los momentos clave (un fallo grave, una herida, la salud que
  cae, un día nuevo). Puede decidir el final, si el reloj narrativo lo permite (comun/reglas.py).
- final: el personaje vive el final que decidió el Director y escribe sus últimos mensajes; la partida termina.
- resumen: rehace el resumen acumulado de la conversación cada RESUMEN_CADA mensajes.

El reloj de la historia avanza con la hora real, a la velocidad de la partida (1×, 2× o 4×), y empieza a la hora que
dijo el Director. Las llamadas al modelo las hace el worker del PC; si no está disponible, lanzan NoDisponible y la
cola reintenta. Si se agota el margen, la cola llama a `respaldo`: el personaje manda el mensaje de respaldo que dejó
escrito al irse o, si estaba en el comunicador, «se corta la señal» hasta que el PC vuelva.

Horas de silencio (las del jugador, en su zona horaria): el personaje no vuelve ni le pasa nada visible mientras
duran, salvo que el jugador esté escribiendo en ese momento. Lo que tocaba se aplaza al final del silencio.
"""

from __future__ import annotations

import json
import logging
import random
import time
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from comun import biblia, dados, director, guia, personaje, prompts, reglas, tablas
from vps.db import DB

log = logging.getLogger("juego")

TURNOS_POR_REVISION = 10   # el Director revisa cada tantos turnos del personaje
TURNOS_REVISION_FINAL = 4  # pasado el máximo de días, más a menudo (tiene que llevarla a un final)
TURNOS_ENTRE_URGENTES = 2  # revisiones por un momento clave: como poco, separadas por tantos turnos
RESUMEN_CADA = 40          # mensajes nuevos que piden rehacer el resumen acumulado
MENSAJES_CONTEXTO = 80     # mensajes que se cargan de la base de datos para el contexto
RETRASO_MAX = 600          # segundos como mucho entre dos mensajes seguidos del personaje
VELOCIDADES = (1, 2, 4)
JUGADOR_ACTIVO = 30 * 60   # si escribió hace menos de esto, está despierto aunque sea hora de silencio
RECONEXION = 10 * 60       # tras cortarse la señal, cuándo se intenta volver (luego, cuando haya PC)
# Sesiones cortas (comun/guia.py): pasado esto, se le pide que cierre la decisión y se vaya; más allá, se le obliga
SESION_CERRAR = (7, 15 * 60)    # turnos en el comunicador, o segundos reales desde que volvió
SESION_FORZAR = (9, 22 * 60)
ESPERA = 4 * 60            # si nadie le contesta en tanto (segundos reales tras su último mensaje), se va
DESPEDIDA = 2 * 60         # si le escriben hasta tanto después de su mensaje de irse, contesta una vez y se va
LEIDO_AL_LLEGAR = 1.0      # con el comunicador abierto, segundos hasta que un mensaje del jugador sale leído
# Abandono: cada vuelta sin nada nuevo del jugador cuenta. Las ausencias se alargan (minutos del mundo, como poco)
# y a la vuelta número ABANDONO_FINAL el Director decide cómo acaba la historia sin él (director.final_abandono).
AUSENCIA_SIN_RESPUESTA = (180, 480)
ABANDONO_FINAL = 3
SILENCIO_DEFECTO = {"desde": "23:00", "hasta": "08:00", "zona": "Europe/Madrid"}


class Aplazar(Exception):
    """El evento no toca todavía (horas de silencio): vuelve a la cola para `hasta`, sin contar como intento."""

    def __init__(self, hasta: float, payload: dict):
        super().__init__(f"aplazado hasta {hasta:.0f}")
        self.hasta, self.payload = hasta, payload


# --- reloj -------------------------------------------------------------------------------------------------------

def _hhmm(ts: float) -> str:
    t = time.gmtime(ts)
    return f"{t.tm_hour:02d}:{t.tm_min:02d}"


def desfase_inicial(hora_mundo: str, ahora: float) -> float:
    """Segundos a sumar a la hora real para que ahora sea `hora_mundo` (la historia «vive» en UTC + desfase)."""
    h, m = (int(x) for x in hora_mundo.split(":"))
    medianoche = ahora - ahora % 86400
    return medianoche + h * 3600 + m * 60 - ahora


def velocidad(e: dict) -> float:
    return e.get("velocidad", 1)


def mundo(e: dict, ts: float) -> float:
    """La hora del mundo (segundos, en la «UTC» de la historia) que corresponde a una hora real."""
    inicio_real = e.get("inicio_real_seg", e["inicio_mundo_seg"] - e["desfase_seg"])
    return e["inicio_mundo_seg"] + (ts - inicio_real) * velocidad(e)


def segundos_reales(e: dict, minutos_mundo: float) -> float:
    return minutos_mundo * 60 / velocidad(e)


def sincronizar(partida: dict, ahora: float):
    e = partida["estado"]
    t = mundo(e, ahora)
    e["hora_mundo"] = _hhmm(t)
    dia = int(t // 86400 - e["inicio_mundo_seg"] // 86400) + 1
    if dia > e.get("dia_partida", 1):
        e["dias_sin_evento"] = e.get("dias_sin_evento", 0) + dia - e.get("dia_partida", 1)
    e["dia_partida"] = dia
    reglas.drenar(e, t)
    if e.get("en_comunicador"):
        e["minutos_en_comunicador"] = int((ahora - e.get("en_comunicador_desde", ahora)) * velocidad(e) // 60)


# --- horas de silencio ---------------------------------------------------------------------------------------------

def _silencio(brief: dict) -> tuple[int, int, tzinfo] | None:
    s = brief.get("silencio", SILENCIO_DEFECTO)
    if not s:
        return None
    try:
        zona: tzinfo = ZoneInfo(s.get("zona") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zona = timezone.utc
    desde, hasta = (int(x[:2]) * 60 + int(x[3:5]) for x in (s["desde"], s["hasta"]))
    return (desde, hasta, zona) if desde != hasta else None


def en_silencio(brief: dict, ts: float) -> bool:
    s = _silencio(brief)
    if s is None:
        return False
    desde, hasta, zona = s
    local = datetime.fromtimestamp(ts, zona)
    m = local.hour * 60 + local.minute
    return desde <= m < hasta if desde < hasta else (m >= desde or m < hasta)


def fin_silencio(brief: dict, ts: float) -> float:
    """Cuándo acaba el silencio en el que cae `ts` (o `ts` si no es hora de silencio)."""
    if not en_silencio(brief, ts):
        return ts
    _, hasta, zona = _silencio(brief)
    local = datetime.fromtimestamp(ts, zona)
    fin = local.replace(hour=hasta // 60, minute=hasta % 60, second=0, microsecond=0)
    if fin <= local:
        fin += timedelta(days=1)
    return fin.timestamp()


def jugador_activo(db: DB, pid: int, ahora: float) -> bool:
    return db.uno("SELECT 1 FROM mensajes WHERE partida_id = ? AND autor = 'jugador' AND enviado_at > ?",
                  pid, ahora - JUGADOR_ACTIVO) is not None


# --- el comunicador ----------------------------------------------------------------------------------------------

def mecanica(biblia_: dict | None) -> str:
    """mensajes (móvil, satélite…), terminal (equipo fijo) o directo (radio: sin nadie escuchando, se pierde)."""
    return ((biblia_ or {}).get("canal") or {}).get("mecanica") or "mensajes"


def limite_caracteres(biblia_: dict | None) -> int:
    return ((biblia_ or {}).get("canal") or {}).get("limite_caracteres") or 0


def partir(texto: str, limite: int) -> list[str]:
    """Parte un mensaje largo en trozos de como mucho `limite` caracteres, por palabras (como un móvil con SMS)."""
    if not limite or len(texto) <= limite:
        return [texto]
    trozos, actual = [], ""
    for palabra in texto.split():
        while len(palabra) > limite:
            if actual:
                trozos.append(actual)
                actual = ""
            trozos.append(palabra[:limite])
            palabra = palabra[limite:]
        if not palabra:
            continue
        if actual and len(actual) + 1 + len(palabra) > limite:
            trozos.append(actual)
            actual = palabra
        else:
            actual = f"{actual} {palabra}" if actual else palabra
    if actual:
        trozos.append(actual)
    return trozos


def llega_ahora(e: dict, mec: str) -> bool | None:
    """¿Un mensaje del jugador llega ya al personaje? True: recibido (✓✓); False: queda pendiente (✓);
    None: se pierde (canal directo sin nadie escuchando)."""
    if e.get("en_comunicador"):
        return True
    if mec == "directo":
        return None
    if e.get("sin_senal"):
        return False
    if mec == "terminal":
        return True
    return bool(e.get("dispositivo_encendido", True))


# --- cargar y guardar ----------------------------------------------------------------------------------------------

def cargar(db: DB, pid: int) -> dict:
    p = db.partida(pid)
    filas = db.q("SELECT * FROM (SELECT * FROM mensajes WHERE partida_id = ? AND autor != 'sistema' AND perdido = 0 "
                 "ORDER BY id DESC LIMIT ?) ORDER BY id", pid, MENSAJES_CONTEXTO)
    e = p["estado_mundo"] or {}
    hora = (lambda ts: _hhmm(mundo(e, ts))) if "inicio_mundo_seg" in e else _hhmm
    return {"id": pid, "idioma": p["idioma"], "biblia": p["biblia"], "estado": p["estado_mundo"],
            "memoria": p["memoria"], "brief": p["brief"],
            "conversacion": [{"autor": f["autor"], "texto": f["texto"], "hora": hora(f["enviado_at"])}
                             for f in filas]}


def guardar(db: DB, partida: dict):
    db.guardar_partida(partida["id"], biblia=partida["biblia"], estado_mundo=partida["estado"],
                       memoria=partida["memoria"])


# --- turnos del personaje -----------------------------------------------------------------------------------------

def _linea(autor: str, texto: str, nombre: str, tx: dict) -> str:
    return f"{nombre if autor == 'personaje' else tx['jugador_nombre']}: {texto}"


def traducir(partida: dict, textos: list[str], hasta: int) -> list[str] | None:
    """La historia va siempre en inglés; los mensajes del personaje se guardan también en español (Hy-MT2 en el
    PC), y la web enseña el idioma que tenga elegido el jugador. Lo que escribe el jugador no se traduce.
    hasta: la conversación anterior a estos textos (contexto del traductor). Devuelve None si no se puede ahora:
    el turno sigue en inglés y el evento «traducir» lo hace luego."""
    traductor = partida.get("traductor")
    if not textos or traductor is None:
        return None
    tx = prompts.textos(partida["idioma"])
    nombre = partida["biblia"]["personaje"]["nombre"].split()[0]
    contexto = [_linea(x["autor"], x["texto"], nombre, tx) for x in partida["conversacion"][:hasta]
                if x["autor"] != "sistema"][-6:]
    try:
        return traductor(textos, contexto, nombre)
    except Exception as e:  # noqa: BLE001 — el turno no se pierde por la traducción
        log.warning("partida %s: sin traducción ahora (%s); se hará luego", partida["id"], e)
        return None


TRADUCIR_TANDA = 30


def pedir_traduccion(db: DB, pid: int, ahora: float):
    """Si a esta partida le quedan mensajes del personaje sin traducir, un evento «traducir» (cuando haya PC)."""
    if db.uno("SELECT 1 FROM mensajes WHERE partida_id = ? AND autor = 'personaje' AND texto_es IS NULL", pid) \
            and not db.pendiente(pid, "traducir"):
        db.nuevo_evento(pid, "traducir", ahora)


def traducir_pendientes(db: DB, pid: int, traductor: Callable, ahora: float):
    """Traduce una tanda de mensajes del personaje que se quedaron sin español (PC apagado, partidas de antes)."""
    p = db.partida(pid)
    if p is None or not p["biblia"]:
        return
    filas = db.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'personaje' AND texto_es IS NULL "
                 "ORDER BY enviado_at, id LIMIT ?", pid, TRADUCIR_TANDA)
    if not filas:
        return
    tx = prompts.textos(p["idioma"])
    nombre = p["biblia"]["personaje"]["nombre"].split()[0]
    antes = db.q("SELECT * FROM (SELECT * FROM mensajes WHERE partida_id = ? AND autor != 'sistema' AND "
                 "(enviado_at < ? OR (enviado_at = ? AND id < ?)) ORDER BY enviado_at DESC, id DESC LIMIT 6) "
                 "ORDER BY enviado_at, id", pid, filas[0]["enviado_at"], filas[0]["enviado_at"], filas[0]["id"])
    contexto = [_linea(f["autor"], f["texto"], nombre, tx) for f in antes]
    for f, es in zip(filas, traductor([f["texto"] for f in filas], contexto, nombre)):
        db.x("UPDATE mensajes SET texto_es = ? WHERE id = ?", es, f["id"])
    # el evento que corre ahora sigue «haciendo»: pedir_traduccion no pediría la siguiente tanda
    if db.uno("SELECT 1 FROM mensajes WHERE partida_id = ? AND autor = 'personaje' AND texto_es IS NULL", pid) \
            and not db.uno("SELECT 1 FROM eventos WHERE partida_id = ? AND tipo = 'traducir' AND estado = 'pendiente'",
                           pid):
        db.nuevo_evento(pid, "traducir", ahora)


def nivel_sesion(e: dict, ahora: float) -> int:
    """0 normal, 1 toca cerrar la sesión (decidir e irse), 2 tiene que irse en este turno."""
    turnos = e.get("turnos_sesion", 0)
    segundos = ahora - e.get("en_comunicador_desde", ahora)
    if turnos >= SESION_FORZAR[0] or segundos >= SESION_FORZAR[1]:
        return 2
    if turnos >= SESION_CERRAR[0] or segundos >= SESION_CERRAR[1]:
        return 1
    return 0


def ultimo_del_personaje(db: DB, pid: int) -> float:
    """Cuándo llega (o llegó) su último mensaje: lo nuevo va detrás, aunque quede una ráfaga por enviar."""
    f = db.uno("SELECT MAX(enviado_at) AS t FROM mensajes WHERE partida_id = ? AND autor = 'personaje'", pid)
    return (f and f["t"]) or 0


def cancelar_espera(db: DB, pid: int):
    db.x("UPDATE eventos SET estado = 'cancelado' WHERE partida_id = ? AND tipo = 'espera' AND estado = 'pendiente'",
         pid)


def turno_personaje(db: DB, llm: Callable, partida: dict, suceso: str, ahora: float, rng: random.Random,
                    final: bool = False, nivel: int | None = None, eleccion_previa: dict | None = None) -> dict:
    """Pide un turno, guarda los mensajes con su retraso, tira los dados, programa la vuelta si se va (o la espera,
    si se queda) y pide al Director que revise cuando toca. final: sus últimos mensajes (sin dados, sin vuelta, sin
    Director). nivel: el de la sesión (None: según cuánto lleva en el comunicador). eleccion_previa: la que ya tenía
    al irse (despedida): si no la cambia, se queda con sus dados."""
    idioma = partida["idioma"]
    tx = prompts.textos(idioma)
    e = partida["estado"]
    # Lo que tiene que saber antes de contestar: lo que pasó mientras no estaba, notas y el resultado de los dados
    for s in e.pop("sucesos_pendientes", []):
        suceso = prompts.t(tx["sucesos_mientras"], texto=s) + "\n\n" + suceso
    for nota in e.pop("notas_turno", []):
        suceso = nota + "\n\n" + suceso
    if e.get("dados_pendientes"):
        suceso = e.pop("dados_pendientes") + "\n\n" + suceso
    if e.get("en_peligro") and not final:
        suceso += "\n\n" + tx["en_peligro"]
    salud_antes, heridas_antes = e["salud"], len(e.get("heridas", []))
    antes = len(partida["conversacion"])
    if nivel is None:
        nivel = 0 if final else nivel_sesion(e, ahora)
    r = personaje.turno(llm, partida, suceso, idioma, mecanica(partida["biblia"]), nivel)
    if not r.datos:
        raise RuntimeError("el personaje no devolvió nada")
    # Partida en español: lo que lee el jugador se traduce ya (el PC está encendido), también el mensaje de respaldo
    nuevos = [x["texto"] for x in partida["conversacion"][antes:]]
    despertar = r.datos.get("siguiente_despertar")
    traducidos = traducir(partida, nuevos + ([despertar["mensaje_respaldo"]] if despertar else []), antes)
    # Mensajes: cada uno llega cuando toca según su retraso, contado desde que termina la generación (o desde su
    # último mensaje, si aún queda alguno por llegar: dos ráfagas no se mezclan)
    t = max(ahora, time.time(), ultimo_del_personaje(db, partida["id"]))
    for i, (msg, texto) in enumerate(zip(r.datos.get("mensajes", []), nuevos)):
        t += min(msg.get("retraso_seg", 0), RETRASO_MAX)
        db.mensaje(partida["id"], "personaje", texto, enviado_at=t, texto_es=traducidos[i] if traducidos else None)
    if nuevos and not traducidos and partida.get("traductor"):  # sin traductor configurado, solo inglés
        pedir_traduccion(db, partida["id"], ahora)
    if r.avisos:
        log.info("partida %s: %s", partida["id"], "; ".join(r.avisos))
    if final:
        return r.datos
    # Salud: la muerte avisa antes (si no, no baja de 1); si llega, el Director escribe el final
    salud = reglas.tras_turno(partida)
    # Dados: el resultado se le da en el siguiente turno
    clave = salud is not None or e["salud"] < 50 <= salud_antes or len(e.get("heridas", [])) > heridas_antes
    acc = r.datos.get("accion")
    e.pop("ultima_tirada", None)
    if acc:
        res = dados.tirar(acc["riesgo"], rng)
        db.x("INSERT INTO tiradas (partida_id, accion, riesgo, resultado, at) VALUES (?, ?, ?, ?, ?)",
             partida["id"], acc["descripcion"], acc["riesgo"], res, ahora)
        e["dados_pendientes"] = prompts.t(tx["dados"], accion=acc["descripcion"], resultado=tx[f"dados_{res}"])
        e["ultima_tirada"] = {"riesgo": acc["riesgo"], "resultado": res}
        clave = clave or (res == "fallo" and acc["riesgo"] != "bajo")
    # Se va: vuelve dentro de en_minutos del mundo (contados desde su último mensaje). Si va a hacer lo que se
    # decidió, los dados dicen ya cómo le irá (el Director lo cuenta al volver: comun/guia.py)
    cancelar_espera(db, partida["id"])
    e["turnos_sesion"] = e.get("turnos_sesion", 0) + 1
    if despertar and not e.get("muriendo"):
        e["dispositivo_encendido"] = despertar.get("dispositivo_encendido", True)
        payload = dict(despertar, salio_at=t)
        if traducidos:
            payload["mensaje_respaldo_es"] = traducidos[-1]
        eleccion = r.datos.get("eleccion")
        e["se_fue_at"] = t  # cuándo llega su mensaje de irse (DESPEDIDA)
        if eleccion_previa and (not eleccion or eleccion["que"] == eleccion_previa["que"]):
            payload["eleccion"] = eleccion_previa
        elif eleccion:
            riesgo = guia.riesgo_de(eleccion)
            payload["eleccion"] = {"que": eleccion["que"], "riesgo": riesgo, "resultado": dados.tirar(riesgo, rng)}
        minutos = despertar["en_minutos"]
        n = e.get("vueltas_sin_respuesta", 0)
        if n:  # el jugador no ha contestado desde que volvió: tarda más en volver a mirar
            minutos = max(minutos, AUSENCIA_SIN_RESPUESTA[min(n, len(AUSENCIA_SIN_RESPUESTA)) - 1])
        db.nuevo_evento(partida["id"], "despertar", t + segundos_reales(e, minutos), payload)
    elif e.get("en_comunicador"):
        # Se queda: si nadie le contesta en un rato, se irá a hacer algo y volverá a mirar
        db.nuevo_evento(partida["id"], "espera", t + ESPERA, {"desde": t})
    # Revisión del Director: cada N turnos, en los momentos clave y una vez al día como poco
    e["turnos_desde_director"] = e.get("turnos_desde_director", 0) + 1
    cada = TURNOS_REVISION_FINAL if reglas.fase(partida) in ("pasado", "obligado") else TURNOS_POR_REVISION
    toca = (e["turnos_desde_director"] >= cada or salud == "muerte"
            or (clave and e["turnos_desde_director"] >= TURNOS_ENTRE_URGENTES)
            or e.get("dia_partida", 1) > e.get("dia_ultima_revision", 1))
    if toca and not e.get("final") and not db.pendiente(partida["id"], "director"):
        db.nuevo_evento(partida["id"], "director", ahora)
        e["turnos_desde_director"] = 0
        e["dia_ultima_revision"] = e.get("dia_partida", 1)
    pedir_resumen(db, partida, ahora)
    return r.datos


def pedir_resumen(db: DB, partida: dict, ahora: float):
    desde = partida["memoria"].get("resumen_hasta", 0)
    n = db.uno("SELECT COUNT(*) AS n FROM mensajes WHERE partida_id = ? AND id > ? AND autor != 'sistema' "
               "AND perdido = 0", partida["id"], desde)["n"]
    if n >= RESUMEN_CADA and not db.pendiente(partida["id"], "resumen"):
        db.nuevo_evento(partida["id"], "resumen", ahora)


def _texto_jugador(filas) -> str:
    return "\n".join(f"- {f['texto']}" for f in filas)


def _volver(e: dict, ahora: float):
    e["en_comunicador"], e["en_comunicador_desde"], e["minutos_en_comunicador"] = True, ahora, 0
    e["turnos_sesion"] = 0
    e.pop("sin_senal", None)
    e.pop("se_fue_at", None)
    e["dispositivo_encendido"] = True


def vuelta_guiada(llm: Callable, partida: dict, payload: dict, minutos) -> dict | None:
    """Al volver de hacer algo: el Director cuenta qué pasó y prepara la sesión siguiente (si la partida aún no
    tenía guía, la prepara antes). Devuelve la resolución, o None."""
    idioma = partida["idioma"]
    if not partida["memoria"].get("guia") and not guia.preparar(llm, partida, idioma):
        return None
    el = payload.get("eleccion") or {"que": payload.get("motivo") or "?", "resultado": "exito"}
    return guia.resolver(llm, partida, el["que"], el["resultado"], minutos, idioma)


# --- eventos -------------------------------------------------------------------------------------------------------

def silencio(db: DB, evento, brief: dict | None = None, e: dict | None = None, ahora: float | None = None,
             rng: random.Random | None = None) -> Aplazar | None:
    """Horas de silencio: nada que le escriba al jugador por iniciativa del personaje, salvo que esté despierto.
    Devuelve el aplazamiento si el evento no toca ahora (el motor lo mira también sin PC, antes del respaldo)."""
    ahora = ahora or time.time()
    rng = rng or random.Random()
    pid, tipo = evento["partida_id"], evento["tipo"]
    if brief is None or e is None:
        p = db.partida(pid)
        if p is None or p["estado"] != "activa":
            return None
        brief, e = p["brief"], p["estado_mundo"] or {}
    habla = tipo in ("despertar", "final") or (tipo == "suceso" and e.get("en_comunicador"))
    if habla and en_silencio(brief, ahora) and not jugador_activo(db, pid, ahora):
        payload = json.loads(evento["payload_json"] or "{}")
        fin = fin_silencio(brief, ahora) + rng.uniform(0, 20 * 60)
        return Aplazar(fin, dict(payload, noche=True) if tipo == "despertar" else payload)
    return None


def atender(db: DB, evento, llms: dict[str, Callable], ahora: float | None = None, rng: random.Random | None = None):
    """Ejecuta un evento. llms: {"rapida": ..., "fondo": ...}. Puede lanzar NoDisponible (se reintenta) o Aplazar."""
    ahora = ahora or time.time()
    rng = rng or random.Random()
    pid = evento["partida_id"]
    tipo = evento["tipo"]
    payload = json.loads(evento["payload_json"] or "{}")
    if db.partida(pid) is None:  # borrada
        return
    if tipo == "biblia":
        return crear_historia(db, pid, llms["fondo"], ahora, rng, llms.get("traductor"))
    if tipo == "traducir":  # también en partidas terminadas: se leen igual
        if llms.get("traductor"):
            traducir_pendientes(db, pid, llms["traductor"], ahora)
        return
    p = db.partida(pid)
    if p is None or p["estado"] != "activa":
        return
    partida = cargar(db, pid)
    partida["traductor"] = llms.get("traductor")
    sincronizar(partida, ahora)
    tx = prompts.textos(partida["idioma"])
    e = partida["estado"]

    a = silencio(db, evento, partida["brief"], e, ahora, rng)
    if a:
        raise a

    if tipo == "respuesta" and payload.get("despedida") and not e.get("en_comunicador"):
        # Le escribieron justo cuando se iba: contesta una vez (puede cambiar de plan) y se va
        filas = db.no_leidos(pid)
        vuelta = db.pendiente(pid, "despertar")
        if filas and vuelta and e.pop("se_fue_at", None) is not None:
            previa = json.loads(vuelta["payload_json"] or "{}")
            db.x("UPDATE eventos SET estado = 'cancelado' WHERE id = ?", vuelta["id"])
            e["en_comunicador"] = True
            suceso = prompts.t(tx["despedida"], mensajes=_texto_jugador(filas))
            turno_personaje(db, llms["rapida"], partida, suceso, ahora, rng, nivel=2,
                            eleccion_previa=previa.get("eleccion"))
            e.pop("se_fue_at", None)  # una sola vez: lo siguiente lo lee al volver
            db.marcar_leidos([f["id"] for f in filas], ahora)

    elif tipo == "respuesta":
        filas = db.no_leidos(pid)
        if not filas or not e.get("en_comunicador"):
            return  # ya contestó, o se fue: lo leerá al volver
        suceso = prompts.t(tx["jugador"], mensajes=_texto_jugador(filas))
        e["vueltas_sin_respuesta"] = 0
        if e.get("por_resolver"):  # volvió sin PC (mensaje de respaldo): ahora sabe qué pasó mientras no estaba
            d = vuelta_guiada(llms["fondo"], partida, e.pop("por_resolver"), "?")
            if d:
                suceso = guia.texto_vuelta(d, "", partida["idioma"]) + "\n\n" + suceso
        turno_personaje(db, llms["rapida"], partida, suceso, ahora, rng)
        db.marcar_leidos([f["id"] for f in filas], ahora)

    elif tipo == "espera":
        # Nadie le ha contestado desde su último mensaje: se va y volverá a mirar
        escrito = db.uno("SELECT 1 FROM mensajes WHERE partida_id = ? AND autor = 'jugador' AND enviado_at > ?",
                         pid, payload.get("desde", 0))
        if not e.get("en_comunicador") or escrito or db.pendiente(pid, "respuesta"):
            return
        minutos = max(1, round((ahora - payload.get("desde", ahora)) * velocidad(e) / 60))
        turno_personaje(db, llms["rapida"], partida, prompts.t(tx["espera"], minutos=minutos), ahora, rng, nivel=2)

    elif tipo == "despertar":
        filas = db.no_leidos(pid)
        if not payload.get("reconexion"):
            e["vueltas_sin_respuesta"] = 0 if filas else e.get("vueltas_sin_respuesta", 0) + 1
            if e["vueltas_sin_respuesta"] >= ABANDONO_FINAL and director.final_abandono(
                    llms["fondo"], partida, e["vueltas_sin_respuesta"], partida["idioma"]):
                # Nadie contesta desde hace mucho: la historia acaba sin el jugador (lo vive el evento «final»)
                db.x("UPDATE eventos SET estado = 'cancelado' WHERE partida_id = ? AND estado = 'pendiente' "
                     "AND tipo IN ('despertar', 'suceso', 'director', 'espera')", pid)
                db.nuevo_evento(pid, "final", ahora)
                guardar(db, partida)
                return
        pend = (prompts.t(tx["vuelta_con_mensajes"], mensajes=_texto_jugador(filas)) if filas
                else tx["vuelta_sin_mensajes"])
        if "salio_at" in payload:
            minutos = max(1, round((ahora - payload["salio_at"]) * velocidad(e) / 60))
        else:
            minutos = payload.get("en_minutos", "?")
        if payload.get("reconexion"):
            suceso = prompts.t(tx["vuelta_senal"], minutos=minutos, pendientes=pend)
        elif payload.get("tras_respaldo"):
            # Dejó su mensaje de respaldo sin PC y se fue: ahora vuelve de verdad y sabe qué pasó entretanto
            previo = e.pop("por_resolver", None) or {}
            d = vuelta_guiada(llms["fondo"], partida, previo, minutos) if previo else None
            suceso = prompts.t(tx["vuelta"], minutos=minutos, motivo=previo.get("motivo", ""),
                               pendientes=guia.texto_vuelta(d, pend, partida["idioma"]) if d else pend)
            if previo.get("noche"):
                suceso = tx["vuelta_noche"] + "\n" + suceso
        else:
            d = vuelta_guiada(llms["fondo"], partida, payload, minutos)
            suceso = prompts.t(tx["vuelta"], minutos=minutos, motivo=payload.get("motivo", ""),
                               pendientes=guia.texto_vuelta(d, pend, partida["idioma"]) if d else pend)
            if payload.get("noche"):
                suceso = tx["vuelta_noche"] + "\n" + suceso
        _volver(e, ahora)
        turno_personaje(db, llms["fondo"], partida, suceso, ahora, rng)
        db.marcar_leidos([f["id"] for f in filas], ahora)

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
            db.marcar_leidos([f["id"] for f in filas], ahora)

    elif tipo == "director":
        if e.get("final"):
            return  # ya está decidido
        d = director.revisar(llms["fondo"], partida, partida["idioma"])
        ev = d["evento"]
        if d["final"]:
            # Se acabó: lo que estaba programado sobra; el personaje vive el final (vuelva o no al comunicador)
            db.x("UPDATE eventos SET estado = 'cancelado' WHERE partida_id = ? AND estado = 'pendiente' "
                 "AND tipo IN ('despertar', 'suceso', 'director', 'espera')", pid)
            db.nuevo_evento(pid, "final", ahora)
            ev = None
        if ev and ev.get("visible_para_personaje"):
            db.nuevo_evento(pid, "suceso", ahora + segundos_reales(e, ev.get("cuando_minutos", 0)),
                            {"texto": ev["texto"]})
        elif ev:  # algo que pasa sin que el personaje lo note: queda como nota del Director
            m = partida["memoria"]
            m["notas_director"] = (m.get("notas_director", []) + [f"(world, unseen) {ev['texto']}"])[-director.NOTAS_GUARDADAS:]

    elif tipo == "final":
        f = e.get("final")
        if not f:
            return
        filas = db.no_leidos(pid)
        clave_tx = "final_muerte" if f["tipo"] == "muerte" else "final"
        suceso = prompts.t(tx[clave_tx], escena=f["escena"])
        if filas:
            suceso = prompts.t(tx["jugador"], mensajes=_texto_jugador(filas)) + "\n\n" + suceso
        _volver(e, ahora)
        turno_personaje(db, llms["fondo"], partida, suceso, ahora, rng, final=True)
        db.marcar_leidos([f_["id"] for f_ in filas], ahora)
        e["finalizada"] = True
        guardar(db, partida)
        terminar(db, pid, ahora, fin=True)
        return

    elif tipo == "resumen":
        desde = partida["memoria"].get("resumen_hasta", 0)
        filas = db.q("SELECT * FROM (SELECT * FROM mensajes WHERE partida_id = ? AND id > ? AND autor != 'sistema' "
                     "AND perdido = 0 ORDER BY id DESC LIMIT 300) ORDER BY id", pid, desde)
        if filas:
            hora = lambda ts: _hhmm(mundo(e, ts))  # noqa: E731
            nuevos = [{"autor": f_["autor"], "texto": f_["texto"], "hora": hora(f_["enviado_at"])} for f_ in filas]
            texto = director.resumir(llms["fondo"], partida, nuevos, partida["idioma"])
            if texto:
                partida["memoria"]["resumen"] = texto
                partida["memoria"]["resumen_hasta"] = filas[-1]["id"]

    guardar(db, partida)
    responder_pendientes(db, pid, ahora)


def terminar(db: DB, pid: int, ahora: float, fin: bool = False):
    """La partida termina: con su final (fin=True, mensaje «fin» en el chat cuando haya llegado lo último que
    escribió) o abandonada por el jugador. Lo pendiente se cancela."""
    db.x("UPDATE eventos SET estado = 'cancelado' WHERE partida_id = ? AND estado = 'pendiente'", pid)
    if fin:
        ultimo = db.uno("SELECT MAX(enviado_at) AS t FROM mensajes WHERE partida_id = ?", pid)
        db.mensaje(pid, "sistema", "fin", enviado_at=max(ahora, (ultimo["t"] or ahora)) + 1)
    db.guardar_partida(pid, estado="terminada", terminada=ahora)


def nada_pronto(db: DB, ahora: float, margen: float) -> bool:
    """¿Nada que generar en un rato (ningún evento en los próximos `margen` segundos)? Entonces el PC puede soltar el
    modelo. Un personaje que espera en el comunicador siempre tiene su «espera» a ESPERA segundos (< margen), así que
    mientras el jugador pueda contestarle no se suelta; las partidas viejas que se quedaron en el comunicador sin
    espera no lo bloquean."""
    return db.uno("SELECT 1 FROM eventos WHERE estado IN ('pendiente', 'haciendo') AND wake_at < ?",
                  ahora + margen) is None


def responder_pendientes(db: DB, pid: int, ahora: float):
    """Si el personaje está en el comunicador y tiene mensajes sin leer (escritos mientras se generaba, o mientras
    no había PC), toca contestar."""
    p = db.partida(pid)
    if p and p["estado"] == "activa" and (p["estado_mundo"] or {}).get("en_comunicador") and db.no_leidos(pid) \
            and not db.pendiente(pid, "respuesta"):
        db.nuevo_evento(pid, "respuesta", ahora)


class Cancelada(Exception):
    """La partida se abandonó o se borró mientras se creaba: no se sigue gastando el PC en ella."""


def crear_historia(db: DB, pid: int, llm: Callable, ahora: float, rng: random.Random,
                   traductor: Callable | None = None):
    """Crear la historia son muchas llamadas al modelo seguidas (biblia, revisión, guía, primer mensaje): antes de
    cada una se mira si la partida sigue «creando». Si no, se corta ahí (la llamada en curso no se puede parar)."""
    def cortable(f):
        if f is None:
            return None

        def g(*a, **k):
            if (db.partida(pid) or {}).get("estado") != "creando":
                raise Cancelada
            return f(*a, **k)
        return g
    try:
        _crear_historia(db, pid, cortable(llm), ahora, rng, cortable(traductor))
    except Cancelada:
        log.info("partida %s abandonada o borrada mientras se creaba: no sigo", pid)


def _crear_historia(db: DB, pid: int, llm: Callable, ahora: float, rng: random.Random,
                    traductor: Callable | None = None):
    p = db.partida(pid)
    if p is None or p["estado"] != "creando":
        return
    idioma = p["idioma"]
    t = tablas.cargar(idioma)
    semilla = tablas.semilla(rng, t)
    brief = tablas.Brief(**{k: v for k, v in p["brief"].items() if k in tablas.Brief.__dataclass_fields__})
    anterior = continuacion(db, p["partida_anterior_id"], idioma) if p.get("partida_anterior_id") else None
    partida = biblia.generar(llm, semilla, brief, idioma, primer_mensaje=False, anterior=anterior)
    # Generar tarda minutos: si entretanto la abandonó o la borró, lo hecho se tira (si no, resucitaría «activa»)
    sigue = lambda: (db.partida(pid) or {}).get("estado") == "creando"  # noqa: E731
    if not sigue():
        return
    e = partida["estado"]
    e["desfase_seg"] = desfase_inicial(e["hora_mundo"], ahora)
    e["inicio_mundo_seg"] = ahora + e["desfase_seg"]
    e["inicio_real_seg"] = ahora
    e["velocidad"] = p["brief"].get("velocidad", 1)
    e["en_comunicador_desde"] = ahora
    db.guardar_partida(pid, titulo=partida["biblia"]["titulo"], biblia=partida["biblia"],
                       estado_mundo=e, memoria=partida["memoria"], revision=partida["revision"])
    partida = cargar(db, pid)
    partida["traductor"] = traductor
    sincronizar(partida, ahora)
    tx = prompts.textos(idioma)
    suceso = tx["primer_mensaje"]
    prep = guia.preparar(llm, partida, idioma)  # gancho, preguntas obvias, primera decisión
    if prep:
        suceso += "\n" + prompts.t(tx["primer_gancho"], gancho=prep["gancho"])
    if not sigue():
        return
    turno_personaje(db, llm, partida, suceso, ahora, rng)
    if not sigue():  # abandonada durante el primer turno: sus eventos fuera, y sigue terminada
        db.x("UPDATE eventos SET estado = 'cancelado' WHERE partida_id = ? AND estado = 'pendiente'", pid)
        return
    guardar(db, partida)
    db.guardar_partida(pid, estado="activa")  # activa cuando ya tiene su primer mensaje


def continuacion(db: DB, pid: int, idioma: str) -> str | None:
    """Lo que la nueva historia tiene que saber de la anterior (para continuarla)."""
    p = db.partida(pid)
    if not p or not p["biblia"]:
        return None
    b, e, m = p["biblia"], p["estado_mundo"] or {}, p["memoria"] or {}
    pe = b["personaje"]
    final = e.get("final") or {}
    datos = {
        "title": b["titulo"], "premise": b["premisa"], "world_rules": b["reglas_mundo"],
        "character": {k: pe.get(k) for k in ("nombre", "oficio", "edad", "origen", "rasgo", "defecto", "trasfondo",
                                             "voz")},
        "player_role": b.get("papel_jugador"),
        "ending": {"type": final.get("tipo"), "why": final.get("motivo"), "scene": final.get("escena")}
        if final else "abandoned before the end",
        "secrets": [s.get("concretado") or s["vago"] for s in b.get("secretos", [])],
        "summary": m.get("resumen", ""),
        "facts": (m.get("hechos") or [])[-12:],
    }
    return prompts.t(prompts.textos(idioma)["continuacion"],
                     anterior=json.dumps(datos, ensure_ascii=False, indent=1))


# --- sin PC: respaldo o «sin señal» --------------------------------------------------------------------------------

def tiene_respaldo(evento) -> bool:
    """¿Hay algo que hacer si el PC no llega a tiempo? (Si no, el evento espera al PC lo que haga falta.)"""
    if evento["tipo"] in ("respuesta", "suceso"):
        return True
    if evento["tipo"] == "despertar":
        return bool(json.loads(evento["payload_json"] or "{}").get("mensaje_respaldo"))
    return False


def respaldo(db: DB, evento, ahora: float | None = None) -> str:
    """El PC no ha estado disponible durante el margen. Devuelve qué se hizo (para el registro)."""
    ahora = ahora or time.time()
    pid, tipo = evento["partida_id"], evento["tipo"]
    payload = json.loads(evento["payload_json"] or "{}")
    p = db.partida(pid)
    if p is None or p["estado"] != "activa":
        return "partida no activa"
    partida = cargar(db, pid)
    sincronizar(partida, ahora)
    e = partida["estado"]
    tx = prompts.textos(partida["idioma"])

    if tipo == "despertar":
        # Vuelve y manda el mensaje que dejó escrito. Lo que le escribieron lo lee (lo contestará la IA cuando
        # haya PC); en el siguiente turno sabrá que volvió y qué tenía pendiente.
        db.mensaje(pid, "personaje", payload["mensaje_respaldo"], enviado_at=ahora,
                   texto_es=payload.get("mensaje_respaldo_es"))
        if not payload.get("mensaje_respaldo_es"):
            pedir_traduccion(db, pid, ahora)
        nota = prompts.t(tx["vuelta_respaldo"], motivo=payload.get("motivo", ""),
                         mensaje=payload["mensaje_respaldo"])
        if payload.get("noche"):
            nota = tx["vuelta_noche"] + "\n" + nota
        e.setdefault("notas_turno", []).append(nota)
        if not payload.get("reconexion"):
            e["por_resolver"] = payload  # el Director contará qué pasó en cuanto haya PC
        # Sin PC no puede contestar: deja el mensaje y se va otra vez (no se queda «en el comunicador» sin nadie
        # que escriba por él). Vuelve en cuanto haya PC, sin otro mensaje inventado.
        e["en_comunicador"], e["minutos_en_comunicador"], e["dispositivo_encendido"] = False, 0, True
        e.pop("sin_senal", None)
        cancelar_espera(db, pid)
        db.marcar_recibidos(pid, ahora)
        guardar(db, partida)
        otro = db.uno("SELECT 1 FROM eventos WHERE partida_id = ? AND tipo = 'despertar' AND id != ? AND estado IN "
                      "('pendiente', 'haciendo', 'pausado')", pid, evento["id"])  # este mismo aún no está «hecho»
        if not otro:
            db.nuevo_evento(pid, "despertar", ahora + 60, {"tras_respaldo": True, "salio_at": ahora})
        return "mensaje de respaldo"

    if not e.get("en_comunicador"):
        if tipo == "suceso":  # ya no está: le llegará al volver
            e.setdefault("sucesos_pendientes", []).append(payload["texto"])
            guardar(db, partida)
        return "nada (no está en el comunicador)"
    # En el comunicador y sin PC: se corta la señal. Vuelve cuando haya PC (el despertar no tiene respaldo).
    if tipo == "suceso":
        e.setdefault("sucesos_pendientes", []).append(payload["texto"])
    db.mensaje(pid, "sistema", "sin_senal", enviado_at=ahora)
    e["en_comunicador"], e["minutos_en_comunicador"], e["sin_senal"] = False, 0, True
    cancelar_espera(db, pid)
    guardar(db, partida)
    if not db.pendiente(pid, "despertar"):
        db.nuevo_evento(pid, "despertar", ahora + RECONEXION, {"reconexion": True, "salio_at": ahora})
    return "sin señal"


def al_volver_el_pc(db: DB, ahora: float) -> int:
    """El PC vuelve a estar disponible: se contesta lo que quedó sin leer en el comunicador. Devuelve cuántas."""
    # Lo que esperaba al PC (volver tras un corte o tras el mensaje de respaldo, crear una historia…) va ya
    db.x("UPDATE eventos SET wake_at = ? WHERE estado = 'pendiente' AND fallo_desde IS NOT NULL AND wake_at > ?",
         ahora, ahora)
    for f in db.q("SELECT DISTINCT partida_id FROM mensajes WHERE autor = 'personaje' AND texto_es IS NULL"):
        pedir_traduccion(db, f["partida_id"], ahora)
    n = 0
    for f in db.q("SELECT id FROM partidas WHERE estado = 'activa'"):
        if not db.pendiente(f["id"], "respuesta"):
            responder_pendientes(db, f["id"], ahora)
            n += db.pendiente(f["id"], "respuesta") is not None
    return n


# --- lo que hace el jugador ----------------------------------------------------------------------------------------

def mensaje_jugador(db: DB, pid: int, texto: str, ahora: float | None = None) -> list[int]:
    """Guarda lo que escribe el jugador (partido si el canal tiene límite de caracteres) con su marca según el
    canal, y pide respuesta si el personaje está en el comunicador. Devuelve los ids."""
    ahora = ahora or time.time()
    p = db.partida(pid)
    e = p["estado_mundo"] or {}
    activa = p["estado"] == "activa"
    llega = llega_ahora(e, mecanica(p["biblia"])) if activa else False
    # Como en WhatsApp: «leído» es «lo ha abierto», no «ha terminado de leerlo». En el comunicador lo tiene
    # abierto: leído al momento (LEIDO_AL_LLEGAR, para que se vea pasar de ✓✓ a azul). Fuera, al volver.
    # Recién ido (su mensaje de irse llegó hace menos de DESPEDIDA): aún lo ve, y contesta una vez antes de irse
    despedida = (activa and llega and not e.get("en_comunicador") and e.get("se_fue_at") is not None
                 and ahora <= e["se_fue_at"] + DESPEDIDA)
    mirando = activa and llega and (e.get("en_comunicador") or despedida)
    leido = ahora + LEIDO_AL_LLEGAR if mirando else None
    ids = [db.mensaje(pid, "jugador", trozo, enviado_at=ahora + i * 0.001, recibido_at=ahora if llega else None,
                      perdido=llega is None, leido_at=leido)
           for i, trozo in enumerate(partir(texto, limite_caracteres(p["biblia"])))]
    if activa and e.get("en_comunicador") and not db.pendiente(pid, "respuesta"):
        # 2 s: si manda varios seguidos, los lee juntos. (La página no enseña «escribiendo…» hasta que lo ha leído.)
        db.nuevo_evento(pid, "respuesta", ahora + 2)
    elif despedida and not db.pendiente(pid, "respuesta"):
        db.nuevo_evento(pid, "respuesta", ahora + 2, {"despedida": True})
    return ids
