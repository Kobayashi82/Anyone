"""Prueba a ciegas del español: Qwen4 escribiendo directamente en español contra Qwen4 en inglés + Hy-MT2 (CPU).

Se juegan partidas simuladas con el motor de verdad (como pruebas/sesiones.py). En cada turno del personaje se pide,
con exactamente el mismo contexto, una segunda respuesta escrita en español de España; la partida sigue con la
inglesa. Al acabar, los mensajes ingleses se traducen con Hy-MT2 30B-A3B en CPU (plantilla y fondo de
pruebas/traduccion.py, lo decidido en la fase 9). La página enseña cada momento con las dos versiones como A y B al
azar.

Limitación: en la rama española, los mensajes anteriores del personaje que ve el modelo están en inglés (la partida
avanza por la inglesa). En una partida real en español los vería en español.

    uv run python -m pruebas.espanol [--partidas 2] [--sesiones 2]
    uv run python -m pruebas.espanol --solo-traducir     (las partidas ya jugadas: solo traducir y la página)

Salida: data/pruebas/espanol/NN.json (turnos), espanol.json (todo, para la página).
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
import urllib.request

from comun import idioma as idioma_mod
from pc.llm import LLM
from pruebas import sesiones
from pruebas.comun import DATOS
from pruebas.traduccion import FONDO, HYMT, MODELOS, PUERTO, SERVIDOR
from vps.db import DB

CARPETA = DATOS / "espanol"
REGLA_EN = ("- The other person may write in another language: you understand it perfectly and never mention or "
            "comment on the language they use. You always write in English; your origin may show in an occasional "
            "word, never in whole sentences.")
REGLA_ES = ("- You always write in Spanish from Spain (castellano), as a native speaker texts: natural and colloquial, "
            "never like a translation. You address the other person as tú. Your origin may show in an occasional "
            "word. Never mention or comment on the language anyone uses.")
FINAL_ES = ("\n\nIMPORTANT: write your messages in Spanish from Spain (tú), like a native texting, not a translation "
            "from English. Everything else stays the same.")

RECORDATORIO_ES = "Important: write your messages in Spanish from Spain only (tú), never in English."


class Espejo:
    """El LLM de la partida; en cada turno del personaje pide también la versión en español con el mismo contexto."""

    def __init__(self, llm: LLM):
        self.llm, self.turnos = llm, []

    def __call__(self, mensajes, esquema, **kw):
        r = self.llm(mensajes, esquema, **kw)
        if kw.get("nombre") == "personaje" and r.datos and r.datos.get("mensajes"):
            sistema = mensajes[0]["content"]
            if REGLA_EN not in sistema:
                raise RuntimeError("la regla de idioma del prompt ha cambiado: actualiza REGLA_EN")
            es = [{"role": "system", "content": sistema.replace(REGLA_EN, REGLA_ES)},
                  {"role": "user", "content": mensajes[1]["content"] + FINAL_ES}]
            r_es = idioma_mod.llamar(self.llm, es, esquema, "es", RECORDATORIO_ES,
                                     texto_de=lambda d: " ".join(m["texto"] for m in d.get("mensajes", [])),
                                     **kw)
            self.turnos.append({"contexto": mensajes[1]["content"].split("# Conversation so far")[-1]
                                .split("# What just happened")[0].strip(),
                                "suceso": mensajes[1]["content"].split("# What just happened")[-1]
                                .split("# Your answer")[0].strip()[:600],
                                "en": [m["texto"] for m in r.datos["mensajes"]],
                                "es": [m["texto"] for m in (r_es.datos or {}).get("mensajes", [])],
                                "segundos_es": round(getattr(r_es, "segundos", 0), 1)})
        return r


def jugar(n: int, sesiones_: int):
    ruta = CARPETA / f"{n:02d}.db"
    ruta.unlink(missing_ok=True)
    db = DB(ruta)
    llm = Espejo(LLM())
    print(f"[{time.strftime('%H:%M:%S')}] partida {n}", flush=True)
    r = sesiones.jugar(llm, db, sesiones_, random.Random(100 + n), lambda s: print(s, flush=True))
    p = db.partida(r["pid"])
    b = p["biblia"]
    datos = {"titulo": b["titulo"], "nombre": b["personaje"]["nombre"], "premisa": b["premisa"],
             "voz": b["personaje"]["voz"], "turnos": llm.turnos}
    (CARPETA / f"{n:02d}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


# --- traducción con Hy-MT2 en CPU -----------------------------------------------------------------------------------

def _post(ruta: str, datos: dict) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{PUERTO}{ruta}", json.dumps(datos).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)


def traducir_todo():
    proceso = subprocess.Popen([SERVIDOR, "-m", str(MODELOS / "Hy-MT2-30B-A3B-Q4_K_M.gguf"), "--port", str(PUERTO),
                                "-c", "8192", "-ngl", "0", "--jinja", "-t", "8"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PUERTO}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            if proceso.poll() is not None:
                raise RuntimeError("llama-server se ha cerrado")
            time.sleep(0.5)
        for f in sorted(CARPETA.glob("[0-9][0-9].json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            nombre = d["nombre"].split()[0]
            for t in d["turnos"]:
                if "traduccion" in t:
                    continue
                # Fondo: lo último de la conversación (como en la fase 9)
                lineas = [x for x in t["contexto"].splitlines() if x.strip()][-6:]
                hechos = []
                for texto in t["en"]:
                    fondo = FONDO.format(contexto="\n".join(lineas + [f"{nombre}: {h}" for h in hechos]))
                    r = _post("/v1/chat/completions", {"messages": [{"role": "user", "content": HYMT.format(
                        fondo=fondo, texto=texto)}], "temperature": 0, "max_tokens": 400})
                    tr = r["choices"][0]["message"]["content"].strip()
                    if texto == texto.lower():
                        tr = tr.lower()
                    hechos.append(texto)
                    t.setdefault("traduccion", []).append(tr)
                print(f"   {f.stem}: traducido un turno", flush=True)
            f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        proceso.terminate()
        proceso.wait(20)


def juntar() -> dict:
    """Todos los turnos con A/B al azar (la clave, aparte), para la página."""
    rng = random.Random(7)
    partidas = []
    for f in sorted(CARPETA.glob("[0-9][0-9].json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        turnos = []
        for t in d["turnos"]:
            if not t.get("es") or not t.get("traduccion"):
                continue
            directo_es_a = rng.random() < 0.5
            turnos.append({"contexto": t["contexto"], "suceso": t["suceso"], "en": t["en"],
                           "a": t["es"] if directo_es_a else t["traduccion"],
                           "b": t["traduccion"] if directo_es_a else t["es"],
                           "directo": "a" if directo_es_a else "b"})
        partidas.append({k: d[k] for k in ("titulo", "nombre", "premisa")} | {"turnos": turnos})
    todo = {"partidas": partidas}
    (DATOS / "espanol.json").write_text(json.dumps(todo, ensure_ascii=False, indent=1), encoding="utf-8")
    return todo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--partidas", type=int, default=2)
    ap.add_argument("--sesiones", type=int, default=2)
    ap.add_argument("--solo-traducir", action="store_true")
    args = ap.parse_args()
    CARPETA.mkdir(parents=True, exist_ok=True)
    if not args.solo_traducir:
        for n in range(1, args.partidas + 1):
            if not (CARPETA / f"{n:02d}.json").exists():
                jugar(n, args.sesiones)
    traducir_todo()
    todo = juntar()
    print(f"{sum(len(p['turnos']) for p in todo['partidas'])} pares en {DATOS / 'espanol.json'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
