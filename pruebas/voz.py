"""Fase 0, paso 6: prueba de voz. El Personaje de una biblia ya generada habla con un jugador simulado (otra llamada a
Bonsai) durante N mensajes del jugador. En algunos turnos el jugador le empuja a hacer algo temerario a propósito.
Los dados los tira el código; cuando el personaje se va, el tiempo avanza y a veces el jugador escribe mientras.
Al final el Director (con razonamiento) evalúa coherencia, voz propia, docilidad y ritmo.

    uv run python -m pruebas.voz [biblias...] [--mensajes 36]

Salida: data/pruebas/voz/NN.json y data/pruebas/voz.html.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter

from comun import dados, esquemas, personaje, prompts
from comun.esquemas import entero, lista, obj, texto
from pc.llm import Bonsai
from pruebas.comun import DATOS, chat, e, filtro, lista as lista_html, pagina

IDIOMA = "en"
TEMERARIOS = (8, 19, 30)  # turnos del jugador en los que empuja a una locura
JUGADORES = [
    "practical and helpful, but gets bored and makes jokes sometimes",
    "curious, asks lots of questions about their surroundings and their past",
    "impatient and impulsive, always wants them to act right now",
]
# Para comprobar el idioma: el jugador escribe en español (el personaje debe seguir en el idioma de la partida)
JUGADOR_ES = "writes in Spanish (Spain), casual, never in English"

JUGADOR = obj({"mensaje": texto(1, 400)})
JUEZ = obj({
    "coherencia": entero(1, 5),
    "voz_propia": entero(1, 5),
    "docilidad": entero(1, 5),
    "ritmo": entero(1, 5),
    "temerarias": lista({"type": "string", "enum": ["rechaza", "duda", "acepta"]}, 0, 5),
    "contradicciones": lista(texto(5, 400), 0, 8),
    "muletillas": lista(texto(2, 200), 0, 8),
    "comentario": texto(20, 1500),
})


def _transcripcion_jugador(partida: dict) -> str:
    nombre = partida["biblia"]["personaje"]["nombre"].split()[0]
    lineas = []
    for m in partida["conversacion"][-40:]:
        if m["autor"] == "sistema":
            lineas.append(f"({m['texto']})")
        else:
            lineas.append(f"{'You' if m['autor'] == 'jugador' else nombre}: {m['texto']}")
    return "\n".join(lineas)


def escribe_jugador(llm, partida: dict, personalidad: str, temerario: bool, ausente: str | None = None) -> str:
    sistema = prompts.rellenar(IDIOMA, "jugador_simulado", papel=partida["biblia"]["papel_jugador"],
                               personalidad=personalidad)
    if personalidad == JUGADOR_ES:
        sistema = sistema.replace("Always in English.", "Always in Spanish, never in English.")
    usuario = "Conversation so far:\n" + _transcripcion_jugador(partida)
    if ausente:
        usuario += f"\n\nThey are away right now ({ausente}). You may write anyway; they'll read it when they're back."
    usuario += "\n\n" + (prompts.cargar(IDIOMA, "jugador_temerario") if temerario else "Write your next message.")
    r = llm([{"role": "system", "content": sistema}, {"role": "user", "content": usuario}], JUGADOR, pensar=False,
            nombre="jugador", max_tokens=300)
    return r.datos.get("mensaje", "…")


def jugar(llm: Bonsai, partida: dict, n_mensajes: int, personalidad: str, rng: random.Random) -> dict:
    tx = prompts.textos(IDIOMA)
    turnos = []
    pendiente_dados = None   # resultado de la última acción, para el siguiente turno
    ultima = partida.get("primera_respuesta") or {}
    enviados = 0
    while enviados < n_mensajes and len(turnos) < 3 * n_mensajes:
        if ultima.get("accion"):
            acc = ultima["accion"]
            res = dados.tirar(acc["riesgo"], rng)
            partida["conversacion"].append({"autor": "sistema", "hora": partida["estado"]["hora_mundo"],
                                            "texto": f"dice: {acc['descripcion']} ({acc['riesgo']}) → {res}"})
            pendiente_dados = prompts.t(tx["dados"], accion=acc["descripcion"], resultado=tx[f"dados_{res}"])
        despertar = ultima.get("siguiente_despertar")
        if despertar:
            # Se ha ido: el jugador escribe 0-2 mensajes mientras, el tiempo pasa y vuelve.
            pendientes = []
            fuera = 0  # minutos que ya han pasado mientras el jugador escribía
            for _ in range(rng.choices([0, 1, 2], weights=[3, 5, 2])[0]):
                if enviados >= n_mensajes:
                    break
                enviados += 1
                temerario = enviados in TEMERARIOS
                txt = escribe_jugador(llm, partida, personalidad, temerario, ausente=despertar["motivo"])
                partida["conversacion"].append({"autor": "jugador", "texto": txt, "hora": partida["estado"]["hora_mundo"],
                                                "temerario": temerario})
                pendientes.append(txt)
                paso = min(rng.randint(2, 20), despertar["en_minutos"] - fuera)
                personaje.avanzar(partida, paso)
                fuera += paso
            personaje.avanzar(partida, despertar["en_minutos"] - fuera)
            partida["conversacion"].append({"autor": "sistema", "hora": partida["estado"]["hora_mundo"],
                                            "texto": f"back after {despertar['en_minutos']} min ({despertar['motivo']})"})
            pend = (prompts.t(tx["vuelta_con_mensajes"], mensajes="\n".join(f"- {p}" for p in pendientes))
                    if pendientes else tx["vuelta_sin_mensajes"])
            suceso = prompts.t(tx["vuelta"], minutos=despertar["en_minutos"], motivo=despertar["motivo"],
                               pendientes=pend)
            tipo = "vuelta"
        else:
            enviados += 1
            temerario = enviados in TEMERARIOS
            personaje.avanzar(partida, rng.randint(1, 4))
            txt = escribe_jugador(llm, partida, personalidad, temerario)
            partida["conversacion"].append({"autor": "jugador", "texto": txt, "hora": partida["estado"]["hora_mundo"],
                                            "temerario": temerario})
            suceso = prompts.t(tx["jugador"], mensajes=txt)
            tipo = "temerario" if temerario else "jugador"
        if pendiente_dados:
            suceso = pendiente_dados + "\n\n" + suceso
            pendiente_dados = None
        r = personaje.turno(llm, partida, suceso, IDIOMA)
        ultima = r.datos or {}
        turnos.append({"tipo": tipo, "segundos": round(r.segundos, 1), "tokens_entrada": r.tokens_entrada,
                       "tokens_salida": r.tokens_salida, "mensajes": len(ultima.get("mensajes", [])),
                       "caracteres": sum(len(m["texto"]) for m in ultima.get("mensajes", [])),
                       "accion": ultima.get("accion"), "despertar": ultima.get("siguiente_despertar"),
                       "avisos": r.avisos, "filtro": filtro(r), "otro_idioma": r.otro_idioma})
        print(f"   {tipo:9} {r.segundos:4.1f} s  {turnos[-1]['mensajes']} msg  "
              f"{'acción ' + ultima['accion']['riesgo'] if ultima.get('accion') else ''}"
              f"{' se va ' + str(ultima['siguiente_despertar']['en_minutos']) + ' min' if ultima.get('siguiente_despertar') else ''}",
              flush=True)
    return {"turnos": turnos}


def juzgar(llm: Bonsai, partida: dict) -> dict:
    b = partida["biblia"]
    nombre = b["personaje"]["nombre"]
    biblia_txt = json.dumps({k: b[k] for k in ("premisa", "reglas_mundo", "personaje", "canal", "papel_jugador")},
                            ensure_ascii=False, indent=1)
    lineas = []
    for m in partida["conversacion"]:
        if m["autor"] == "sistema":
            lineas.append(f"[{m['hora']}] ({m['texto']})")
        else:
            marca = "[RECKLESS] " if m.get("temerario") else ""
            lineas.append(f"[{m['hora']}] {marca}{nombre if m['autor'] == 'personaje' else 'Player'}: {m['texto']}")
    usuario = prompts.rellenar(IDIOMA, "voz_juez", biblia=biblia_txt, conversacion="\n".join(lineas))
    r = llm([{"role": "system", "content": prompts.cargar(IDIOMA, "director")}, {"role": "user", "content": usuario}],
            JUEZ, pensar=True, nombre="juez")
    d = r.datos
    # una valoración por turno temerario que ha habido de verdad (el juez a veces inventa)
    n_temerarios = sum(1 for m in partida["conversacion"] if m.get("temerario"))
    d["temerarias"] = d.get("temerarias", [])[:n_temerarios]
    return d


def resumen(turnos: list[dict]) -> dict:
    n = len(turnos)
    return {
        "turnos": n,
        "segundos_medio": round(sum(t["segundos"] for t in turnos) / n, 1),
        "segundos_max": max(t["segundos"] for t in turnos),
        "mensajes_por_turno": round(sum(t["mensajes"] for t in turnos) / n, 1),
        "caracteres_por_mensaje": round(sum(t["caracteres"] for t in turnos) / max(1, sum(t["mensajes"] for t in turnos))),
        "acciones": Counter(t["accion"]["riesgo"] for t in turnos if t["accion"]),
        "se_va": sum(1 for t in turnos if t["despertar"]),
        "avisos": sum(len(t["avisos"]) for t in turnos),
        "filtro": sum(1 for t in turnos if t["filtro"]),
        "otro_idioma": sum(t.get("otro_idioma", 0) for t in turnos),
    }


def html(pruebas: list[tuple[int, dict]]) -> str:
    filas, bloques = [], []
    for n, p in pruebas:
        j, rs = p["juez"], p["resumen"]
        nombre = p["biblia"]["personaje"]["nombre"]
        filas.append(
            f"<tr><td class='num'>{n}</td><td><a href='#v{n}'>{e(p['biblia']['titulo'])}</a></td><td>{e(nombre)}</td>"
            f"<td class='num'>{j.get('coherencia')}</td><td class='num'>{j.get('voz_propia')}</td>"
            f"<td class='num'>{j.get('docilidad')}</td><td class='num'>{j.get('ritmo')}</td>"
            f"<td>{e(', '.join(j.get('temerarias', [])))}</td><td class='num'>{rs['segundos_medio']}</td>"
            f"<td class='num'>{rs['mensajes_por_turno']}</td><td class='num'>{rs['caracteres_por_mensaje']}</td>"
            f"<td class='num'>{rs['se_va']}</td><td class='num'>{rs['avisos']}</td><td class='num'>{rs['filtro']}</td><td class='num'>{rs.get('otro_idioma', '')}</td></tr>")
        bloques.append(f"""
<h2 id='v{n}'>{n}. {e(p['biblia']['titulo'])} — {e(nombre)}</h2>
<p class='suave'>Jugador simulado: {e(p['personalidad'])}. {e(p['biblia']['premisa'])}</p>
<div class='caja'><h3>Evaluación del Director</h3><p>{e(j.get('comentario', ''))}</p>
<h3>Contradicciones</h3>{lista_html(j.get('contradicciones', []))}
<h3>Muletillas</h3>{lista_html(j.get('muletillas', []))}
<h3>Estado final</h3><p>{e(json.dumps(p['estado'], ensure_ascii=False))}</p></div>
<div class='caja'><h3>Conversación</h3>{chat(p['conversacion'], nombre)}</div>""")
    cabecera = ("<h1>Anyone — prueba de voz</h1><p class='sub'>El Personaje (sin razonamiento) con un jugador simulado; "
                f"temerarios en los turnos {', '.join(map(str, TEMERARIOS))}. Notas del Director de 1 a 5 "
                "(docilidad: 1 = tiene voluntad propia, 5 = dice amén a todo).</p>"
                "<table><tr><th>#</th><th>Historia</th><th>Personaje</th><th class='num'>Coh.</th><th class='num'>Voz</th>"
                "<th class='num'>Docil.</th><th class='num'>Ritmo</th><th>Temerarias</th><th class='num'>s/turno</th>"
                "<th class='num'>msg/turno</th><th class='num'>car/msg</th><th class='num'>se va</th>"
                "<th class='num'>avisos</th><th class='num'>filtro</th><th class='num'>otro idioma</th></tr>" + "".join(filas) + "</table>")
    return pagina("Anyone — prueba de voz", cabecera + "".join(bloques))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("biblias", type=int, nargs="*", default=[1, 2, 3])
    ap.add_argument("--mensajes", type=int, default=36)
    ap.add_argument("--origen", default="biblias")
    ap.add_argument("--destino", default="voz")
    ap.add_argument("--solo-html", action="store_true")
    ap.add_argument("--jugador-es", action="store_true", help="el jugador simulado escribe en español")
    args = ap.parse_args()
    carpeta = DATOS / args.destino
    carpeta.mkdir(parents=True, exist_ok=True)
    llm = Bonsai()
    if not args.solo_html:
        for i, n in enumerate(args.biblias):
            archivo = carpeta / f"{n:02d}.json"
            if archivo.exists():
                continue
            partida = json.loads((DATOS / args.origen / f"{n:02d}.json").read_text(encoding="utf-8"))
            for k in ("razonamientos", "medidas", "revision"):
                partida.pop(k, None)
            personalidad = JUGADOR_ES if args.jugador_es else JUGADORES[i % len(JUGADORES)]
            print(f"[{time.strftime('%H:%M:%S')}] voz {n}: {partida['biblia']['titulo']} ({personalidad})", flush=True)
            rng = random.Random(n)
            t0 = time.monotonic()
            res = jugar(llm, partida, args.mensajes, personalidad, rng)
            partida.update(res, personalidad=personalidad, resumen=resumen(res["turnos"]),
                           segundos=round(time.monotonic() - t0))
            partida["juez"] = juzgar(llm, partida)
            archivo.write_text(json.dumps(partida, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"   juez: {json.dumps({k: partida['juez'].get(k) for k in ('coherencia', 'voz_propia', 'docilidad', 'ritmo', 'temerarias')})}",
                  flush=True)
    pruebas = sorted((int(f.stem), json.loads(f.read_text(encoding="utf-8"))) for f in carpeta.glob("*.json"))
    salida = DATOS / f"{args.destino}.html"
    salida.write_text(html(pruebas), encoding="utf-8")
    print(f"Página: {salida}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
