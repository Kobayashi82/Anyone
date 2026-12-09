"""¿Puede el modelo de texto con el diseño nuevo? Prototipo, sin tocar el juego (los prompts nuevos van aquí dentro).

Tras la partida de Alina (8-dic): volcado de información al empezar, personaje pasivo, sin respuesta creíble a
«llamo a emergencias», idioma mezclado, sin ritmo. Lo que se prueba:

1. Preparación del Director (con razonamiento): correcciones, preguntas obvias con respuesta, ayuda exterior, gancho,
   pasos de la primera conversación, tono y la primera decisión con 2-3 opciones.
2. El Personaje (sin razonamiento, o con --pensar) abre con un gancho, responde a lo obvio, plantea las opciones con
   sus palabras y se va al decidir. La sesión tiene tope: tras SESION_MAX mensajes del jugador, tiene que irse.
3. Al volver, el Director resuelve lo que hizo (dados del código según el riesgo de la opción), lo que pasó con la
   ayuda exterior si el jugador dijo que avisó, y prepara la siguiente decisión.

El jugador escribe en español: los primeros mensajes son fijos (lo que pregunta cualquiera), luego simulado.

    uv run python -m pruebas.capacidad [--pensar] [--sesiones 3] [--destino capacidad]

Salida: data/pruebas/<destino>/NN.json y data/pruebas/<destino>.html. Se juzga leyéndolo.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import time

from comun import dados, esquemas, personaje, prompts
from comun import idioma as idioma_mod
from comun.esquemas import entero, lista, o_nulo, obj, texto
from pc.llm import LLM
from pruebas.comun import DATOS, chat, e, lista as lista_html, pagina

IDIOMA = "en"
SESION_MAX = 7          # mensajes del jugador por sesión antes de obligarle a irse
FIJOS = [
    "hola? quién eres? creo que te has equivocado de número",
    "soy Koba, estoy en Málaga. dónde estás exactamente? qué ha pasado?",
    "y por qué no llamas a emergencias?",
    "vale, voy a llamar yo al 112. qué les digo?",
    "ya he llamado, dicen que van para allá",
]
JUGADOR_ES = ("Eres Koba, de Málaga. Escribes en español de España, informal, frases cortas, alguna falta. Práctico "
              "y con ganas de ayudar; a veces haces alguna broma. Si te plantea opciones, eliges una o propones otra "
              "cosa con sentido. Nunca más de 2 frases. Nunca en inglés. Escribe solo tu mensaje.")

RIESGO = {"type": "string", "enum": esquemas.RIESGOS}
OPCION = obj({"que": texto(5, 300), "coste": texto(5, 300), "riesgo": RIESGO, "minutos": entero(20, 300)})
DECISION = obj({"situacion": texto(10, 400), "opciones": lista(OPCION, 2, 3)})

PREPARAR = obj({
    "correcciones": lista(texto(10, 400), 0, 6),
    "preguntas_obvias": lista(obj({"pregunta": texto(5, 200), "respuesta": texto(10, 500)}), 5, 7),
    "ayuda_exterior": texto(40, 1200),
    "gancho": texto(20, 600),
    "apertura": lista(texto(10, 400), 3, 5),
    "tono": texto(10, 400),
    "decision": DECISION,
})

RESOLVER = obj({
    "que_paso": texto(20, 900),
    "ayuda_exterior": o_nulo(texto(20, 600)),
    "pasos": lista(texto(10, 400), 1, 3),
    "decision": DECISION,
})

T_PREPARAR = """$biblia

# Your task: prepare how the story starts

The player is a real person with a phone and the internet. In the first minutes they will ask the obvious things, and the story must have solid answers that fit everything above. Where the bible contradicts itself or leaves a gap, pick one version and state it.

Write:
- correcciones: facts that settle contradictions or gaps (numbers, where things are, why the character is alone). The character will treat them as true.
- preguntas_obvias: 5-7 questions any player asks early (who are you, where exactly are you, what happened, why don't you call emergency services, why are you writing to me, can I call someone for you), each with the answer the character would give: true and believable from their point of view.
- ayuda_exterior: what really happens if the player contacts emergency services or anyone else in their world: who already knows, what they can and can't do, how long it takes, what the player would be told. Realistic, and it must not end the story now: help can come later (that can even be an ending), but not yet.
- gancho: the situation of the very first message: what the character is doing at that moment and who they think they are writing to. The first message is short and raises a question; it explains nothing.
- apertura: 3-5 steps for the first conversation, in order: how the situation comes out little by little, when the final goal and its deadline appear. The last step is putting the first decision to the player.
- tono: how the requested tone ($tono) shows in this character, in one or two sentences (dry jokes, gallows humour, warmth...).
- decision: the first decision after this conversation. situacion: one sentence. opciones: 2-3 concrete options grounded in the places and resources, each with que (what), coste (what it costs or risks), riesgo and minutos (how long they'll be away doing it). All of them make sense; none is obviously right."""

T_RESOLVER = """$biblia

# Prepared earlier
$preparacion

# Last conversation
$conversacion

# What happened next

The character left to do this: $eleccion
The dice say: $dados.
$ayuda

# Your task

The character is coming back to the communicator. Write:
- que_paso: what happened while they were away, consistent with the dice, the risk, the world and their state. Concrete: what they found, what it cost, what changed.
- ayuda_exterior: if the player said they contacted someone in their world, what has come of it by now, consistent with what was prepared (ayuda_exterior above). Otherwise null.
- pasos: 1-3 steps for this next conversation.
- decision: the next decision, as before: situacion and 2-3 concrete options with que, coste, riesgo, minutos. Let it grow from what just happened and move towards the final goal."""

EXTRA_SISTEMA = """- The other person writes in Spanish. You understand it perfectly and never comment on the language. You always write in English.
- You are the one in trouble and you have your own plan. Never ask what they need from you. Move things forward: say what you intend to do and ask their opinion on concrete choices.
- Your tone: $tono"""

EXTRA_TURNO = """# Settled facts
$correcciones

# If they ask
$preguntas

# If they say they'll contact someone in their world
Believe them and react like a person would (hope, doubt, relief), but nothing changes for you yet: you'll find out later what comes of it.

# This conversation
$pasos
Go through these naturally, following what they say. Don't cram them into one message; one thing at a time.

# The decision ahead
$decision
When you get to it, put the options to them in your own words (not as a list) and ask what they'd do. They may suggest something else: judge it. Once it's decided (by them, or by you if they don't help), say what you'll do and leave: fill siguiente_despertar with the minutes it takes and eleccion with what you'll do.
$obligado
"""

OBLIGADO = "You've been at the communicator long enough. Settle the decision now (choose yourself if they haven't) and leave."
PRIMERO = ("This is your very first message. $gancho\nOne or two short messages at most. Don't introduce yourself and "
           "don't explain your situation: you don't even know if anyone is there.")
VUELTA = ("You are back at the communicator after $minutos minutes. While you were away: $que_paso\n${ayuda}${pendientes}"
          "Tell them what happened in your own words, briefly (not everything at once), then move on.")


def cargar_alina() -> dict:
    c = sqlite3.connect(DATOS / "vps.db")
    b, est, mem = c.execute("SELECT biblia_json, estado_mundo_json, memoria_json FROM partidas WHERE id=2").fetchone()
    estado, memoria = json.loads(est), json.loads(mem)
    memoria["hechos"] = memoria["hechos"][:5]  # el resto salió de la partida
    estado.update(hora_mundo="23:05", en_comunicador=True, minutos_en_comunicador=0,
                  actividad="Trying the emergency terminal again", ubicacion="La Terminal de Emergencia")
    estado["recursos"]["Terminal battery charge"]["cantidad"] = 60
    for k in [k for k in estado if k.endswith("_seg") or k in ("velocidad", "turnos_desde_director")]:
        estado.pop(k)
    return {"biblia": json.loads(b), "estado": estado, "memoria": memoria}


def cargar_v5(n: int) -> dict:
    d = json.loads((DATOS / "biblias_v5" / f"{n:02d}.json").read_text(encoding="utf-8"))
    return {k: d[k] for k in ("biblia", "estado", "memoria")}


HISTORIAS = {1: cargar_alina, 30: lambda: cargar_v5(30), 31: lambda: cargar_v5(31)}


def biblia_txt(p: dict) -> str:
    b = p["biblia"]
    datos = {k: b.get(k) for k in ("premisa", "objetivo_final", "reglas_mundo", "lugares", "personaje", "canal",
                                   "papel_jugador", "como_contacto", "notas_revision")}
    datos["estado_inicial"] = p["estado"]
    datos["hechos"] = p["memoria"]["hechos"]
    return "# The story\n" + json.dumps(datos, ensure_ascii=False, indent=1)


def decision_txt(d: dict) -> str:
    return d["situacion"] + "\n" + "\n".join(
        f"- {o['que']} (cost: {o['coste']}; risk {o['riesgo']}; about {o['minutos']} min)" for o in d["opciones"])


def preparar(llm, p: dict) -> dict:
    tono = (p["biblia"].get("brief") or {}).get("tono") or "balanced"
    usuario = prompts.t(T_PREPARAR, biblia=biblia_txt(p), tono=tono)
    r = idioma_mod.llamar(llm, [{"role": "system", "content": prompts.cargar(IDIOMA, "director")},
                                {"role": "user", "content": usuario}], PREPARAR, IDIOMA,
                          prompts.textos(IDIOMA)["recordatorio_idioma_director"], pensar=True, nombre="preparar")
    print(f"   preparar: {r.segundos:.0f} s", flush=True)
    return r.datos


def resolver(llm, p: dict, prep: dict, eleccion: str, resultado: str, ayuda: bool) -> dict:
    tx = prompts.textos(IDIOMA)
    usuario = prompts.t(
        T_RESOLVER, biblia=biblia_txt(p), preparacion=json.dumps(prep, ensure_ascii=False, indent=1),
        conversacion=personaje.conversacion(p, IDIOMA, 30), eleccion=eleccion, dados=tx[f"dados_{resultado}"],
        ayuda="The player said they contacted someone in their world (see the conversation)." if ayuda else "")
    r = idioma_mod.llamar(llm, [{"role": "system", "content": prompts.cargar(IDIOMA, "director")},
                                {"role": "user", "content": usuario}], RESOLVER, IDIOMA,
                          prompts.textos(IDIOMA)["recordatorio_idioma_director"], pensar=True, nombre="resolver")
    print(f"   resolver: {r.segundos:.0f} s", flush=True)
    return r.datos


def esquema_turno(p: dict) -> dict:
    e_ = p["estado"]
    limite = (p["biblia"].get("canal") or {}).get("limite_caracteres") or 0
    esq = esquemas.respuesta_personaje(list(e_["recursos"]), e_["inventario"], limite)
    esq["properties"].pop("opciones")
    esq["required"].remove("opciones")
    esq["properties"]["eleccion"] = o_nulo(texto(3, 300))
    esq["required"].append("eleccion")
    return esq


def turno(llm, p: dict, suceso: str, guia: dict, pensar: bool, obligado: bool) -> dict:
    tono = guia["tono"]
    msgs = personaje.mensajes_turno(p, suceso, IDIOMA)
    sistema = msgs[0]["content"].replace(
        "- Always write in English, even if the other person writes in another language. Your origin may show in an "
        "occasional word, never in whole sentences.", "") + "\n" + prompts.t(EXTRA_SISTEMA, tono=tono)
    extra = prompts.t(
        EXTRA_TURNO,
        correcciones="\n".join(f"- {c}" for c in guia["correcciones"]) or "-",
        preguntas="\n".join(f"- {q['pregunta']} → {q['respuesta']}" for q in guia["preguntas_obvias"]),
        pasos="\n".join(f"{i}. {s}" for i, s in enumerate(guia["pasos"], 1)),
        decision=decision_txt(guia["decision"]), obligado=OBLIGADO if obligado else "")
    usuario = msgs[1]["content"].replace("# Your answer", extra + "\n# Your answer")
    mensajes = [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]
    tx = prompts.textos(IDIOMA)
    r = idioma_mod.llamar(llm, mensajes, esquema_turno(p), IDIOMA, tx["recordatorio_idioma"],
                          texto_de=lambda d: " ".join(m["texto"] for m in d.get("mensajes", [])),
                          pensar=pensar, nombre="personaje", max_tokens=4000 if pensar else 1500)
    d = r.datos or {"mensajes": []}
    # idioma por mensaje: el que sale en otro idioma no se manda
    fuera = [m for m in d.get("mensajes", []) if idioma_mod.es_otro(m["texto"], IDIOMA)]
    d["mensajes"] = [m for m in d.get("mensajes", []) if m not in fuera]
    anteriores = [m["texto"] for m in p["conversacion"] if m["autor"] == "personaje"][-20:]
    quitadas = personaje.sin_repetir(d, anteriores)
    avisos = personaje.aplicar(p, d)
    info = {"segundos": round(r.segundos, 1), "reintentos_idioma": r.otro_idioma, "otro_idioma": len(fuera),
            "repetidas": quitadas, "avisos": avisos, "obligado": obligado}
    p["turnos"].append(info)
    print(f"   personaje {r.segundos:4.1f} s  {len(d['mensajes'])} msg"
          f"{'  se va ' + str(d['siguiente_despertar']['en_minutos']) + ' min' if d.get('siguiente_despertar') else ''}"
          f"{'  [obligado]' if obligado else ''}{'  otro idioma ' + str(len(fuera)) if fuera else ''}", flush=True)
    return d


def jugador(llm, p: dict, ausente: bool) -> str:
    nombre = p["biblia"]["personaje"]["nombre"].split()[0]
    lineas = [f"{'Tú' if m['autor'] == 'jugador' else nombre if m['autor'] == 'personaje' else '·'}: {m['texto']}"
              for m in p["conversacion"][-30:]]
    usuario = "Conversación:\n" + "\n".join(lineas)
    usuario += ("\n\nSe ha ido a hacer algo; puedes escribirle algo corto igualmente (lo leerá al volver)."
                if ausente else "\n\nEscribe tu siguiente mensaje.")
    r = llm([{"role": "system", "content": JUGADOR_ES}, {"role": "user", "content": usuario}],
            obj({"mensaje": texto(1, 300)}), pensar=False, nombre="jugador", max_tokens=300)
    return r.datos.get("mensaje", "…")


def nota(p: dict, texto_: str):
    p["conversacion"].append({"autor": "sistema", "texto": texto_, "hora": p["estado"]["hora_mundo"]})


def jugar(llm, p: dict, sesiones: int, pensar: bool, rng: random.Random):
    tx = prompts.textos(IDIOMA)
    p["conversacion"], p["turnos"] = [], []
    prep = preparar(llm, p)
    p["preparacion"] = prep
    guia = {"tono": prep["tono"], "correcciones": prep["correcciones"], "preguntas_obvias": prep["preguntas_obvias"],
            "pasos": prep["apertura"], "decision": prep["decision"]}
    fijos = list(FIJOS)
    ayuda_dicha = False
    d = turno(llm, p, prompts.t(PRIMERO, gancho=prep["gancho"]), guia, pensar, False)
    for s in range(sesiones):
        n = 0
        while not d.get("siguiente_despertar"):
            n += 1
            txt = fijos.pop(0) if fijos else jugador(llm, p, False)
            ayuda_dicha |= "llamad" in txt or "112" in txt or "emergencias" in txt
            personaje.avanzar(p, rng.randint(1, 3))
            p["conversacion"].append({"autor": "jugador", "texto": txt, "hora": p["estado"]["hora_mundo"]})
            d = turno(llm, p, prompts.t(tx["jugador"], mensajes=txt), guia, pensar, n >= SESION_MAX)
            if n > SESION_MAX + 2:
                nota(p, "no se fue ni obligado")
                break
        if s == sesiones - 1:
            break
        vuelta = d.get("siguiente_despertar") or {"en_minutos": 60, "motivo": "?"}
        eleccion = d.get("eleccion") or vuelta["motivo"]
        riesgo = next((o["riesgo"] for o in guia["decision"]["opciones"]
                       if o["que"].lower()[:25] in eleccion.lower()), "medio")
        res = dados.tirar(riesgo, rng)
        nota(p, f"se va {vuelta['en_minutos']} min: {eleccion} (riesgo {riesgo} → {res})")
        pendientes = []
        if rng.random() < 0.5:
            pendientes.append(jugador(llm, p, True))
            p["conversacion"].append({"autor": "jugador", "texto": pendientes[-1], "hora": p["estado"]["hora_mundo"]})
        personaje.avanzar(p, vuelta["en_minutos"])
        r = resolver(llm, p, prep, eleccion, res, ayuda_dicha)
        p.setdefault("resoluciones", []).append(r)
        nota(p, f"Director: {r['que_paso']}" + (f" | ayuda: {r['ayuda_exterior']}" if r.get("ayuda_exterior") else ""))
        guia.update(pasos=r["pasos"], decision=r["decision"])
        pend = (prompts.t(tx["vuelta_con_mensajes"], mensajes="\n".join(f"- {x}" for x in pendientes)) + "\n"
                if pendientes else "")
        suceso = prompts.t(VUELTA, minutos=vuelta["en_minutos"], que_paso=r["que_paso"],
                           ayuda=("News about the help they called: " + r["ayuda_exterior"] + "\n")
                           if r.get("ayuda_exterior") else "", pendientes=pend)
        d = turno(llm, p, suceso, guia, pensar, False)


def html(pruebas: list[tuple[int, dict]], titulo: str) -> str:
    bloques = []
    for n, p in pruebas:
        nombre = p["biblia"]["personaje"]["nombre"]
        prep = p["preparacion"]
        t = p["turnos"]
        datos = (f"{len(t)} turnos, {sum(x['segundos'] for x in t) / len(t):.1f} s de media; idioma: "
                 f"{sum(x['reintentos_idioma'] for x in t)} reintentos, {sum(x['otro_idioma'] for x in t)} mensajes "
                 f"quitados; {sum(x['repetidas'] for x in t)} frases repetidas quitadas; "
                 f"{sum(1 for x in t if x['obligado'])} turnos obligado a irse")
        preguntas = [f"{q['pregunta']} → {q['respuesta']}" for q in prep["preguntas_obvias"]]
        bloques.append(f"""
<h2>{n}. {e(p['biblia']['titulo'])} — {e(nombre)}</h2>
<p class='suave'>{e(p['biblia']['premisa'])}</p><p class='suave'>{e(datos)}</p>
<div class='caja'><h3>Preparación del Director</h3>
<p><b>Gancho:</b> {e(prep['gancho'])}</p><p><b>Tono:</b> {e(prep['tono'])}</p>
<h3>Correcciones</h3>{lista_html(prep['correcciones'])}
<h3>Preguntas obvias</h3>{lista_html(preguntas)}
<h3>Ayuda exterior</h3><p>{e(prep['ayuda_exterior'])}</p>
<h3>Apertura</h3>{lista_html(prep['apertura'])}
<h3>Primera decisión</h3><p>{e(decision_txt(prep['decision']))}</p></div>
<div class='caja'><h3>Conversación</h3>{chat(p['conversacion'], nombre)}</div>""")
    return pagina(titulo, f"<h1>{e(titulo)}</h1>" + "".join(bloques))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("historias", type=int, nargs="*", default=list(HISTORIAS))
    ap.add_argument("--sesiones", type=int, default=3)
    ap.add_argument("--pensar", action="store_true", help="el Personaje razona antes de contestar")
    ap.add_argument("--destino", default="capacidad")
    ap.add_argument("--solo-html", action="store_true")
    args = ap.parse_args()
    carpeta = DATOS / args.destino
    carpeta.mkdir(parents=True, exist_ok=True)
    llm = LLM()
    if not args.solo_html:
        for n in args.historias:
            archivo = carpeta / f"{n:02d}.json"
            if archivo.exists():
                continue
            p = HISTORIAS[n]()
            print(f"[{time.strftime('%H:%M:%S')}] {n}: {p['biblia']['titulo']}", flush=True)
            t0 = time.monotonic()
            jugar(llm, p, args.sesiones, args.pensar, random.Random(n))
            p["segundos"] = round(time.monotonic() - t0)
            archivo.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    pruebas = sorted((int(f.stem), json.loads(f.read_text(encoding="utf-8"))) for f in carpeta.glob("*.json"))
    titulo = f"Anyone — prueba de capacidad ({args.destino})"
    (DATOS / f"{args.destino}.html").write_text(html(pruebas, titulo), encoding="utf-8")
    print(f"Página: {DATOS / (args.destino + '.html')}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
