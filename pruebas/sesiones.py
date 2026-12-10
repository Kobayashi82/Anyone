"""Prueba de punta a punta de las sesiones cortas: el motor del juego de verdad (vps.juego) sobre una base de datos
temporal, con el reloj simulado, el modelo de verdad y un jugador simulado que escribe en español, a veces dice
tonterías y a veces no contesta (para ver que el personaje se va solo).

    uv run python -m pruebas.sesiones [--partidas 1] [--sesiones 3]

Salida: data/pruebas/sesiones/NN.txt (conversación con los eventos) y NN.db.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time

from comun.esquemas import obj, texto
from pc.llm import LLM
from pruebas.comun import DATOS
from vps import juego
from vps.db import DB

JUGADOR = ("Eres Koba, de Málaga. Escribes en español de España, informal, frases cortas, alguna falta. Práctico y "
           "con ganas de ayudar; a veces haces alguna broma. Si te plantea opciones, eliges una o propones otra cosa "
           "con sentido. Nunca más de 2 frases. Nunca en inglés. Escribe solo tu mensaje.")
TONTERIA = " Esta vez dile una tontería sin sentido (como que construya un cohete de cocos)."
P_SILENCIO = 0.15   # a veces no contesta: el personaje tiene que irse solo
P_TONTERIA = 0.1
P_AUSENTE = 0.4     # mientras está fuera, a veces le escribe algo


def jugador(llm, db: DB, pid: int, nombre: str, extra: str = "", ausente: bool = False) -> str:
    filas = db.q("SELECT autor, texto FROM mensajes WHERE partida_id = ? AND autor != 'sistema' ORDER BY enviado_at, id",
                 pid)[-30:]
    lineas = [f"{'Tú' if f['autor'] == 'jugador' else nombre}: {f['texto']}" for f in filas]
    usuario = "Conversación:\n" + "\n".join(lineas)
    usuario += ("\n\nSe ha ido a hacer algo; escríbele algo corto (lo leerá al volver)." if ausente
                else "\n\nEscribe tu siguiente mensaje." + extra)
    try:
        r = llm([{"role": "system", "content": JUGADOR}, {"role": "user", "content": usuario}],
                obj({"mensaje": texto(1, 300)}), pensar=False, nombre="jugador", max_tokens=300)
    except Exception:  # noqa: BLE001 — un fallo suelto del modelo no tira la prueba
        return "sigues ahí?"
    return (r.datos or {}).get("mensaje") or "…"


def jugar(llm, db: DB, sesiones: int, rng: random.Random, log) -> dict:
    u = db.usuario("prueba")
    pid = db.nueva_partida(u["id"], {"texto": "", "tono": "balanced", "puede_morir": True, "duracion_min_dias": 3,
                                     "duracion_max_dias": 6, "silencio": None})
    ahora = time.time()
    vueltas = 0
    contestado_hasta = 0.0   # último mensaje del personaje al que el jugador ya ha reaccionado (o decidido callar)
    stats = {"turnos": [], "esperas": 0}
    for _ in range(200):
        p = db.partida(pid)
        if p["estado"] in ("terminada", "error"):
            break
        e = p["estado_mundo"] or {}
        nombre = (p["biblia"] or {}).get("personaje", {}).get("nombre", "?").split()[0]
        ev = db.uno("SELECT * FROM eventos WHERE partida_id = ? AND estado = 'pendiente' ORDER BY wake_at, prioridad "
                    "LIMIT 1", pid)
        ultimo = db.uno("SELECT MAX(enviado_at) AS t FROM mensajes WHERE partida_id = ? AND autor = 'personaje'",
                        pid)["t"] or 0
        # El jugador reacciona a lo último que ha llegado (si el personaje sigue ahí), antes del siguiente evento
        if p["estado"] == "activa" and e.get("en_comunicador") and ultimo > contestado_hasta:
            cuando = ultimo + rng.uniform(30, 120)
            if ev is None or cuando < ev["wake_at"]:
                contestado_hasta = ultimo
                if rng.random() < P_SILENCIO:
                    log("   · (el jugador no contesta)")
                    continue
                ahora = max(ahora, cuando)
                txt = jugador(llm, db, pid, nombre, TONTERIA if rng.random() < P_TONTERIA else "")
                juego.mensaje_jugador(db, pid, txt, ahora=ahora)
                continue
        if ev is None:
            break
        ahora = max(ahora, ev["wake_at"])
        if ev["tipo"] == "despertar":
            vueltas += 1
            if vueltas > sesiones:
                break
        payload = json.loads(ev["payload_json"] or "{}")
        log(f"   · [{ev['tipo']}]" + (f" {payload.get('eleccion') or payload.get('motivo') or ''}"
                                      if ev["tipo"] == "despertar" else ""))
        if ev["tipo"] == "espera":
            stats["esperas"] += 1
        n_antes = db.uno("SELECT COUNT(*) AS n FROM mensajes WHERE partida_id = ?", pid)["n"]
        db.x("UPDATE eventos SET estado = 'haciendo' WHERE id = ?", ev["id"])
        t0 = time.monotonic()
        juego.atender(db, ev, {"rapida": llm, "fondo": llm}, ahora=ahora, rng=rng)
        db.x("UPDATE eventos SET estado = 'hecho', hecho = ? WHERE id = ?", ahora, ev["id"])
        nuevos = db.q("SELECT * FROM mensajes WHERE partida_id = ? ORDER BY id LIMIT -1 OFFSET ?", pid, n_antes)
        del_personaje = [m for m in nuevos if m["autor"] == "personaje"]
        if del_personaje:
            stats["turnos"].append(len(del_personaje))
        e2 = db.partida(pid)["estado_mundo"] or {}
        log(f"     ({time.monotonic() - t0:.0f} s, {len(del_personaje)} msg"
            + (", se va" if e.get("en_comunicador") and not e2.get("en_comunicador") else "") + ")")
        # el jugador a veces escribe mientras está fuera; la mitad de esas veces, nada más irse (despedida: le
        # contesta una vez antes de irse)
        if e.get("en_comunicador") and not e2.get("en_comunicador") and rng.random() < P_AUSENTE:
            enseguida = rng.random() < 0.5
            ahora = max(ahora, ultimo_tras(db, pid)) + (rng.uniform(20, 90) if enseguida else rng.uniform(300, 900))
            txt = jugador(llm, db, pid, nombre, ausente=not enseguida)
            juego.mensaje_jugador(db, pid, txt, ahora=ahora)
    return {"pid": pid, **stats}


def ultimo_tras(db: DB, pid: int) -> float:
    """Cuándo llega el último mensaje del personaje (el de irse)."""
    return db.uno("SELECT MAX(enviado_at) AS t FROM mensajes WHERE partida_id = ? AND autor = 'personaje'",
                  pid)["t"] or 0


def transcripcion(db: DB, pid: int) -> str:
    p = db.partida(pid)
    b = p["biblia"]
    t0 = db.uno("SELECT MIN(enviado_at) AS t FROM mensajes WHERE partida_id = ?", pid)["t"] or 0
    lineas = [f"# {b['titulo']} — {b['personaje']['nombre']}", b["premisa"], ""]
    g = p["memoria"].get("guia") or {}
    if g:
        lineas += [f"Tono: {g['tono']}", "Decisión actual: " + g["decision"]["situacion"], ""]
    for m in db.q("SELECT * FROM mensajes WHERE partida_id = ? ORDER BY enviado_at, id", pid):
        minuto = (m["enviado_at"] - t0) / 60
        quien = {"personaje": b["personaje"]["nombre"].split()[0], "jugador": "Koba"}.get(m["autor"], "·")
        lineas.append(f"[+{minuto:6.1f} min] {quien}: {m['texto']}")
    return "\n".join(lineas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--partidas", type=int, default=1)
    ap.add_argument("--sesiones", type=int, default=3)
    ap.add_argument("--semilla", type=int, default=1)
    args = ap.parse_args()
    carpeta = DATOS / "sesiones"
    carpeta.mkdir(parents=True, exist_ok=True)
    llm = LLM()
    for n in range(args.semilla, args.semilla + args.partidas):
        ruta = carpeta / f"{n:02d}.db"
        ruta.unlink(missing_ok=True)
        db = DB(ruta)
        print(f"[{time.strftime('%H:%M:%S')}] partida {n}", flush=True)
        r = jugar(llm, db, args.sesiones, random.Random(n), lambda s: print(s, flush=True))
        texto_ = transcripcion(db, r["pid"])
        t = r["turnos"]
        resumen = (f"\n\n{len(t)} turnos del personaje, {sum(t) / max(1, len(t)):.1f} mensajes por turno "
                   f"(máximo {max(t, default=0)}); esperas sin respuesta: {r['esperas']}")
        (carpeta / f"{n:02d}.txt").write_text(texto_ + resumen, encoding="utf-8")
        print(texto_ + resumen, flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
