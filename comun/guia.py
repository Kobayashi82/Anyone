"""La guía de las sesiones: el Director prepara cada conversación y el personaje la sigue.

La partida va por sesiones cortas. En cada una el personaje sigue unos pasos, plantea una decisión con 2-3 opciones
concretas y, decidida, se va a hacerla. Al volver, el Director cuenta qué pasó (con los dados) y prepara la sesión
siguiente. Se guarda en memoria["guia"]:

- tono, preguntas_obvias, ayuda_exterior: de la preparación, para toda la partida.
- pasos, decision: los de la sesión en curso (los cambia cada resolución).
- planteada: el personaje ya le ha puesto la decisión al jugador (desde entonces no se le enseñan las opciones
  como algo que contar, sino como algo que cerrar).

Las correcciones (datos que deshacen contradicciones de la biblia) pasan a los hechos: el personaje y el Director
las ven como cualquier otro hecho.
"""

from __future__ import annotations

import json

from comun import esquemas, idioma as idioma_mod, personaje, prompts
from comun.esquemas import entero, lista, o_nulo, obj, texto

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

CONVERSACION_RESOLVER = 30


def biblia_txt(partida: dict) -> str:
    """Lo que el Director necesita para preparar o resolver (sin la semilla ni el brief en bruto)."""
    b = partida["biblia"]
    datos = {k: b.get(k) for k in ("premisa", "objetivo_final", "reglas_mundo", "lugares", "personaje", "canal",
                                   "papel_jugador", "como_contacto", "notas_revision")}
    datos["estado"] = {k: v for k, v in partida["estado"].items()
                       if not k.endswith("_seg") and k not in ("velocidad", "en_comunicador_desde", "tensiones")}
    datos["hechos"] = partida["memoria"]["hechos"]
    return "# The story\n" + json.dumps(datos, ensure_ascii=False, indent=1)


def decision_txt(d: dict, idioma: str = "en") -> str:
    tx = prompts.textos(idioma)
    return d["situacion"] + "\n" + "\n".join(prompts.t(tx["guia_opcion"], **o) for o in d["opciones"])


def _director(idioma: str, usuario: str) -> list[dict]:
    return [{"role": "system", "content": prompts.cargar(idioma, "director")}, {"role": "user", "content": usuario}]


def preparar(llm, partida: dict, idioma: str = "en") -> dict | None:
    """Prepara la guía (al crear la historia, o a mitad de una partida que aún no la tenía). La guarda en la
    memoria y añade las correcciones a los hechos. Devuelve la preparación (con el gancho) o None."""
    tx = prompts.textos(idioma)
    m = partida["memoria"]
    hay_charla = any(x["autor"] != "sistema" for x in partida.get("conversacion", []))
    conversacion = prompts.t(tx["guia_conversacion"], resumen=m.get("resumen") or tx["sin_resumen"],
                             conversacion=personaje.conversacion(partida, idioma, CONVERSACION_RESOLVER)) \
        if hay_charla else ""
    tono = (partida["biblia"].get("brief") or {}).get("tono") or "balanced"
    usuario = prompts.rellenar(idioma, "guia_preparar", biblia=biblia_txt(partida), conversacion=conversacion,
                               momento=tx["momento_sigue" if hay_charla else "momento_inicio"], tono=tono)
    r = idioma_mod.llamar(llm, _director(idioma, usuario), PREPARAR, idioma, tx["recordatorio_idioma_director"],
                          pensar=True, nombre="preparar")
    d = r.datos
    if not d:
        return None
    for c in d.get("correcciones", []):
        if c not in m["hechos"]:
            m["hechos"].append(c)
    m["guia"] = {"tono": d["tono"], "preguntas_obvias": d["preguntas_obvias"],
                 "ayuda_exterior": d["ayuda_exterior"], "pasos": d["apertura"], "decision": d["decision"]}
    return d


def resolver(llm, partida: dict, eleccion: str, resultado: str, minutos, idioma: str = "en") -> dict | None:
    """El personaje vuelve de hacer `eleccion` con el resultado de los dados: qué pasó, y la sesión siguiente.
    Actualiza los pasos y la decisión de la guía; devuelve lo que hay que contarle al personaje."""
    tx = prompts.textos(idioma)
    g = partida["memoria"].get("guia")
    if not g:
        return None
    prep = {k: g[k] for k in ("preguntas_obvias", "ayuda_exterior", "decision")}
    usuario = prompts.rellenar(
        idioma, "guia_resolver", biblia=biblia_txt(partida), preparacion=json.dumps(prep, ensure_ascii=False, indent=1),
        conversacion=personaje.conversacion(partida, idioma, CONVERSACION_RESOLVER), eleccion=eleccion,
        dados=tx[f"dados_{resultado}"], minutos=minutos)
    r = idioma_mod.llamar(llm, _director(idioma, usuario), RESOLVER, idioma, tx["recordatorio_idioma_director"],
                          pensar=True, nombre="resolver")
    d = r.datos
    if not d:
        return None
    g["pasos"], g["decision"] = d["pasos"], d["decision"]
    g["planteada"] = False
    return d


def texto_vuelta(d: dict, pendientes: str, idioma: str = "en") -> str:
    """Lo que el personaje sabe al volver: qué pasó mientras no estaba (y noticias de la ayuda, si las hay)."""
    tx = prompts.textos(idioma)
    ayuda = prompts.t(tx["vuelta_ayuda"], texto=d["ayuda_exterior"]) if d.get("ayuda_exterior") else ""
    return prompts.t(tx["vuelta_guia"], que_paso=d["que_paso"], ayuda=ayuda,
                     pendientes=pendientes + "\n" if pendientes else "")


def para_sistema(g: dict, idioma: str = "en") -> str:
    return prompts.t(prompts.textos(idioma)["guia_sistema"], tono=g["tono"])


def para_turno(g: dict, nivel: int, idioma: str = "en") -> str:
    """nivel: 0 normal, 1 toca cerrar la sesión, 2 se va ya (el esquema lo obliga)."""
    tx = prompts.textos(idioma)
    # Ya planteada (lo dijo el personaje: decision_planteada), no se le invita a contarla otra vez: a cerrarla
    decision = prompts.t(tx["guia_decision_dicha" if g.get("planteada") else "guia_decision"],
                         decision=decision_txt(g["decision"], idioma))
    return prompts.t(
        tx["guia_turno"],
        preguntas="\n".join(f"- {q['pregunta']} → {q['respuesta']}" for q in g["preguntas_obvias"]) or "-",
        pasos="\n".join(f"{i}. {s}" for i, s in enumerate(g["pasos"], 1)),
        decision=decision,
        obligado={0: "", 1: tx["sesion_cerrar"], 2: tx["sesion_forzar"]}[nivel])


def riesgo_de(eleccion: dict | None) -> str:
    """El riesgo de lo que se va a hacer, según el personaje (si no lo dijo, bajo)."""
    if eleccion and eleccion.get("riesgo") in esquemas.RIESGOS:
        return eleccion["riesgo"]
    return "bajo"
