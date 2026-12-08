"""Fase 0, paso 5: genera N biblias con semillas al azar y hace una página HTML para leerlas.

    uv run python -m pruebas.biblias [N] [--desde K]

Cada biblia se guarda en data/pruebas/biblias/NN.json (si ya existe, se salta: se puede cortar y seguir).
La página: data/pruebas/biblias.html. Mide tiempo, JSON válido, revisión y si salta el filtro.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter

from comun import biblia, tablas
from pc.llm import Bonsai
from pruebas.comun import DATOS, chat, e, filtro, lista, pagina



def generar_una(llm: Bonsai, n: int, pensar_pasos: bool = False) -> dict:
    rng = random.Random(1000 + n)
    t = tablas.cargar()
    semilla = tablas.semilla(rng, t)
    brief = tablas.brief_al_azar(rng, t)
    desde = len(llm.registro)
    t0 = time.monotonic()
    partida = biblia.generar(llm, semilla, brief, pensar_pasos=pensar_pasos)
    partida["pensar_pasos"] = pensar_pasos
    llamadas = llm.registro[desde:]
    partida["medidas"] = {
        "segundos": round(time.monotonic() - t0, 1),
        "llamadas": [{"nombre": r.nombre, "segundos": round(r.segundos, 1), "tokens_entrada": r.tokens_entrada,
                      "tokens_salida": r.tokens_salida, "razonamiento_chars": len(r.razonamiento), "fin": r.fin,
                      "esperas": r.esperas, "filtro": filtro(r)} for r in llamadas],
    }
    partida["razonamientos"] = {f"{i}-{r.nombre}": r.razonamiento for i, r in enumerate(llamadas)}
    return partida


def _revision_html(rev: dict) -> str:
    filas = []
    for k, v in rev.get("comprobaciones", {}).items():
        clase = "bien" if v.get("ok") else "mal"
        filas.append(f"<li class='{clase}'>{e(k)}: {'ok' if v.get('ok') else e(v.get('problema', ''))}</li>")
    extra = ""
    if rev.get("pasos_a_rehacer"):
        extra = f"<p>Rehacer: {e(', '.join(rev['pasos_a_rehacer']))}. {e(rev.get('instrucciones', ''))}</p>"
    return "<ul>" + "".join(filas) + "</ul>" + extra


def html(partidas: list[tuple[int, dict]]) -> str:
    # Resumen
    filas = []
    nombres, titulos = Counter(), Counter()
    total_seg, filtros = 0.0, 0
    for n, p in partidas:
        b, med = p["biblia"], p["medidas"]
        nombres[b["personaje"]["nombre"].split()[0]] += 1
        for palabra in b["titulo"].lower().replace("the ", "").split():
            titulos[palabra] += 1
        senales = [s for ll in med["llamadas"] for s in ll["filtro"]]
        filtros += bool(senales)
        total_seg += med["segundos"]
        rev = p["revisiones"][0] if p["revisiones"] else {}
        fallos = [k for k, v in rev.get("comprobaciones", {}).items() if not v.get("ok")]
        fallos2 = []
        if len(p["revisiones"]) > 1:
            fallos2 = [k for k, v in p["revisiones"][1].get("comprobaciones", {}).items() if not v.get("ok")]
        tokens = sum(ll["tokens_salida"] for ll in med["llamadas"])
        filas.append(
            f"<tr><td class='num'>{n}</td><td><a href='#b{n}'>{e(b['titulo'])}</a></td>"
            f"<td>{e(b['personaje']['nombre'])}</td><td>{e(b['semilla']['lugar'])}</td>"
            f"<td class='num'>{med['segundos']:.0f}</td><td class='num'>{tokens}</td>"
            f"<td>{e(', '.join(fallos) or 'ok')}{(' → ' + e(', '.join(fallos2) or 'ok')) if p['rehechos'] else ''}</td>"
            f"<td class='{'mal' if senales else 'suave'}'>{e('; '.join(senales) or '—')}</td></tr>")
    repetidos = ", ".join(f"{k} ×{v}" for k, v in nombres.most_common() if v > 1) or "ninguno"
    palabras = ", ".join(f"{k} ×{v}" for k, v in titulos.most_common(8) if v > 1) or "ninguna"
    n_p = len(partidas)
    resumen = (
        f"<h1>Anyone — {n_p} biblias de prueba</h1>"
        f"<p class='sub'>Fase 0. Bonsai 2.5 27B por la entrada compartida de Llama-Swap, con turno de GPU Swap. "
        f"Tiempo medio por biblia (con revisión y primer mensaje): {total_seg / max(1, n_p):.0f} s. "
        f"Con señales de filtro: {filtros}. Nombres repetidos: {e(repetidos)}. Palabras repetidas en títulos: "
        f"{e(palabras)}.</p>"
        "<table><tr><th>#</th><th>Título</th><th>Personaje</th><th>Lugar (semilla)</th><th class='num'>s</th>"
        "<th class='num'>tokens</th><th>Revisión</th><th>Filtro</th></tr>" + "".join(filas) + "</table>")

    bloques = []
    for n, p in partidas:
        b, est, mem = p["biblia"], p["estado"], p["memoria"]
        pe, ca = b["personaje"], b["canal"]
        sem, br = b["semilla"], b["brief"]
        r1 = p.get("primera_respuesta") or {}
        bloques.append(f"""
<h2 id='b{n}'>{n}. {e(b['titulo'])}</h2>
<p class='suave'>{' '.join(f"<span class='etq'>{e(v)}</span>" for v in sem.values())}<br>
Brief: «{e(br['texto'] or 'sorpréndeme')}» · tono {e(br['tono'])} · puede morir: {'sí' if br['puede_morir'] else 'no'}
· {br['duracion_min_dias']}-{br['duracion_max_dias']} días</p>
<div class='caja'>
<h3>Premisa</h3><p>{e(b['premisa'])}</p>
<h3>Objetivo final</h3><p>{e(b['objetivo_final'])}</p>
<h3>Reglas del mundo</h3>{lista(b['reglas_mundo'])}
<h3>Lugares</h3>{lista(f"{l['nombre']}: {l['descripcion']}" for l in b['lugares'])}
<h3>Secretos</h3>{lista(s['vago'] for s in b['secretos'])}
<h3>Finales posibles</h3><p>{e(', '.join(b['tipos_final']))}</p>
</div>
<div class='caja'>
<h3>Personaje</h3><p><b>{e(pe['nombre'])}</b>, {pe['edad']}, {e(pe['oficio'])} ({e(pe['origen'])}).
{e(pe['rasgo'])} / {e(pe['defecto'])}.</p><p>{e(pe['trasfondo'])}</p>
<h3>Voz</h3><p>{e(pe['voz'])}</p>{lista(pe['ejemplos_voz'])}
<h3>Aspecto</h3><p>{e(pe['descripcion_visual'])}</p>
<h3>Sabe</h3>{lista(pe['sabe'])}
</div>
<div class='caja'>
<h3>Canal</h3><p>{e(ca['tipo'])}. <span class='suave'>Funciona: {e(ca['donde_funciona'])}</span></p>{lista(ca['limitaciones'])}
<h3>El jugador</h3><p>{e(b['papel_jugador'])}</p><p class='suave'>{e(b['como_contacto'])}</p>
</div>
<div class='caja'>
<h3>Situación inicial</h3><p>{e(est['hora_mundo'])} · {e(est['ubicacion'])} · {e(est['actividad'])} · salud {est['salud']}
· tensión {est['tension']}</p>
<p>Heridas: {e('; '.join(f"{h['tipo']} ({h['efecto']})" for h in est['heridas']) or '—')}<br>
Recursos: {e(', '.join(f"{k} {v['cantidad']:g} {v['unidad']}" for k, v in est['recursos'].items()))}<br>
Inventario: {e(', '.join(est['inventario']))}<br>Objetivo del tramo: {e(est['objetivo_tramo'])}</p>
<h3>Hechos</h3>{lista(mem['hechos'])}
<h3>Hilos abiertos</h3>{lista(h['texto'] for h in mem['hilos_abiertos'])}
<h3>Semillas</h3>{lista(s['texto'] for s in mem['semillas'])}
</div>
<div class='caja'>
<h3>Revisión del Director</h3>{''.join(_revision_html(r) for r in p['revisiones'])}
{f"<p class='suave'>Pasos rehechos: {e(', '.join(p['rehechos']))}</p>" if p['rehechos'] else ''}
<h3>Primer mensaje</h3>{chat(p['conversacion'], pe['nombre'])}
{f"<p class='suave'>Opciones: {e(' | '.join(r1.get('opciones', [])))}</p>" if r1.get('opciones') else ''}
</div>""")
    return pagina("Anyone — biblias de prueba", resumen + "".join(bloques))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("n", type=int, nargs="?", default=20)
    ap.add_argument("--desde", type=int, default=1)
    ap.add_argument("--solo-html", action="store_true")
    ap.add_argument("--pensar", action="store_true", help="los pasos también con razonamiento (más lento)")
    ap.add_argument("--carpeta", default="biblias")
    args = ap.parse_args()
    carpeta = DATOS / args.carpeta
    carpeta.mkdir(parents=True, exist_ok=True)
    llm = Bonsai()
    if not args.solo_html:
        for n in range(args.desde, args.desde + args.n):
            archivo = carpeta / f"{n:02d}.json"
            if archivo.exists():
                continue
            print(f"[{time.strftime('%H:%M:%S')}] biblia {n}…", flush=True)
            p = generar_una(llm, n, args.pensar)
            archivo.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
            med = p["medidas"]
            print(f"   {p['biblia']['titulo']} — {p['biblia']['personaje']['nombre']} — {med['segundos']:.0f} s, "
                  f"rehechos {p['rehechos'] or '-'}", flush=True)
    partidas = sorted((int(f.stem), json.loads(f.read_text(encoding="utf-8"))) for f in carpeta.glob("*.json"))
    salida = DATOS / f"{args.carpeta}.html"
    salida.write_text(html(partidas), encoding="utf-8")
    print(f"Página: {salida}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
