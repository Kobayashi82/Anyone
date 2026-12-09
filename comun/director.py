"""El Director durante la partida: revisa cada cierto tiempo (y en los momentos clave), fija el objetivo del tramo,
abre y cierra hilos, siembra y usa semillas, concreta y revela secretos, hace evolucionar las heridas, provoca
eventos en el mundo y, cuando el reloj narrativo lo permite, decide el final. El código pone las reglas
(comun/reglas.py): qué finales se permiten, cuándo es obligatorio un evento o un final, y aplica lo que propone.

También escribe el resumen acumulado de la conversación (solo con lo que se dijo: lo ve el Personaje).
"""

from __future__ import annotations

import json
import re

from comun import esquemas, idioma as idioma_mod, personaje, prompts, reglas

NOTAS_GUARDADAS = 5


def _lista(cosas: list[str], ninguna: str = "-") -> str:
    return "\n".join(f"- {c}" for c in cosas) if cosas else ninguna


def _secretos(b: dict, dia: int) -> tuple[list[str], list[str]]:
    """(los que se pueden concretar, los que se pueden revelar). El primer día no se concreta nada: es pronto."""
    concretar = [s["id"] for s in b["secretos"] if not s.get("concretado")] if dia > 1 else []
    revelar = [s["id"] for s in b["secretos"] if s.get("concretado") and not s.get("revelado")]
    return concretar, revelar


def reloj(partida: dict, idioma: str) -> str:
    tx = prompts.textos(idioma)
    e = partida["estado"]
    if e.get("muriendo"):
        return tx["director_muriendo"]
    return prompts.t(tx["reloj_" + reglas.fase(partida)], max=partida["biblia"]["brief"]["duracion_max_dias"])


def mensajes(partida: dict, idioma: str = "en") -> list[dict]:
    b, e, m = partida["biblia"], partida["estado"], partida["memoria"]
    tx = prompts.textos(idioma)
    biblia = {k: v for k, v in b.items() if k not in ("notas_revision", "semilla")}
    estado = {k: e[k] for k in ("hora_mundo", "ubicacion", "en_comunicador", "actividad", "salud", "heridas",
                                "recursos", "inventario", "objetivo_tramo", "tension", "dias_sin_evento") if k in e}
    obligacion = reglas.obligacion(partida)
    finales = reglas.finales_permitidos(partida)
    usuario = prompts.rellenar(
        idioma, "director_revision",
        biblia=json.dumps(biblia, ensure_ascii=False, indent=1),
        notas_revision=_lista(b.get("notas_revision", [])),
        dia=e.get("dia_partida", 1), min_dias=b["brief"]["duracion_min_dias"], max_dias=b["brief"]["duracion_max_dias"],
        reloj=reloj(partida, idioma),
        finales=", ".join(finales) if finales else tx["ninguno_ahora"],
        estado=json.dumps(estado, ensure_ascii=False),
        peligro=tx["director_peligro"] if e.get("en_peligro") and not e.get("muriendo") else "",
        hechos=_lista(m["hechos"]),
        hilos=_lista([f"{h['id']}: {h['texto']}" for h in m["hilos_abiertos"]]),
        semillas=_lista([f"{s['id']}: {s['texto']}" for s in m["semillas"] if not s.get("usada")]),
        notas_director=_lista(m.get("notas_director", [])),
        resumen=m.get("resumen") or tx["sin_resumen"],
        conversacion=personaje.conversacion(partida, idioma, ultimos=40),
        obligacion=tx["obligacion_" + obligacion] if obligacion else "")
    return [{"role": "system", "content": prompts.cargar(idioma, "director")}, {"role": "user", "content": usuario}]


def esquema(partida: dict) -> dict:
    b, e, m = partida["biblia"], partida["estado"], partida["memoria"]
    concretar, revelar = _secretos(b, e.get("dia_partida", 1))
    return esquemas.revision_director(
        [h["id"] for h in m["hilos_abiertos"]], concretar, revelables=revelar,
        semillas=[s["id"] for s in m["semillas"] if not s.get("usada")],
        heridas=list(dict.fromkeys(h["tipo"] for h in e.get("heridas", []))),
        finales=reglas.finales_permitidos(partida), final_obligado=reglas.final_obligado(partida),
        evento_obligado=reglas.obligacion(partida) == "complicar")


def revisar(llm, partida: dict, idioma: str = "en") -> dict:
    """Pide la revisión y la aplica a la partida. Devuelve lo que el código tiene que programar:
    {"evento": ... o None, "final": ... o None}."""
    r = idioma_mod.llamar(llm, mensajes(partida, idioma), esquema(partida), idioma,
                          prompts.textos(idioma)["recordatorio_idioma_director"], pensar=True, nombre="director")
    if not r.datos:
        return {"evento": None, "final": None}
    return aplicar(partida, r.datos)


def aplicar(partida: dict, d: dict) -> dict:
    b, e, m = partida["biblia"], partida["estado"], partida["memoria"]
    dia = e.get("dia_partida", 1)
    e["objetivo_tramo"] = d.get("objetivo_tramo") or e["objetivo_tramo"]
    e["tension"] = d.get("tension", e.get("tension", 0))
    e["tensiones"] = (e.get("tensiones", []) + [e["tension"]])[-10:]
    cerrados = set(d.get("hilos_cerrados", []))
    m["hilos_abiertos"] = [h for h in m["hilos_abiertos"] if h["id"] not in cerrados]
    for texto in d.get("hilos_nuevos", []):
        m["hilos_abiertos"].append({"id": _id(m, "h", "hilos"), "texto": _sin_id(texto), "desde_dia": dia})
    usadas = set(d.get("semillas_usadas", []))
    for s in m["semillas"]:
        if s["id"] in usadas and not s.get("usada"):
            s["usada"], s["usada_dia"] = True, dia
    for texto in d.get("semillas_nuevas", []):
        m["semillas"].append({"id": _id(m, "p", "semillas"), "texto": _sin_id(texto), "plantada_dia": dia,
                              "usada": False})
    for sc in d.get("secretos_concretados", []):
        for s in b["secretos"]:
            if s["id"] == sc["id"] and not s.get("concretado"):
                s["concretado"], s["concretado_dia"] = sc["concretado"], dia
    for sid in d.get("secretos_revelados", []):
        for s in b["secretos"]:
            if s["id"] == sid and s.get("concretado") and not s.get("revelado"):
                # Lo ha descubierto: pasa a ser algo que el personaje sabe
                s["revelado"], s["revelado_dia"] = True, dia
                if s["concretado"] not in m["hechos"]:
                    m["hechos"].append(s["concretado"])
    reglas.evolucionar_heridas(e, d.get("heridas", []))
    for h in d.get("hechos_nuevos", []):
        if h not in m["hechos"]:
            m["hechos"].append(h)
    if d.get("notas_internas"):
        _nota(m, d["notas_internas"])

    evento = d.get("evento")
    if evento:
        e["dias_sin_evento"] = 0
    final = d.get("final")
    if final:
        motivo = reglas.validar_final(partida, final)
        if motivo:
            _nota(m, f"(rejected ending) {motivo}")
            final = None
        else:
            e["final"] = dict(final, dia=dia)
    return {"evento": evento, "final": final}


def _sin_id(texto: str) -> str:
    """El modelo a veces copia el formato de la lista («p4: …»): el id lo pone el código."""
    return re.sub(r"^\s*[hp]\d+\s*[:.)-]\s*", "", texto)


def _nota(m: dict, texto: str):
    m["notas_director"] = (m.get("notas_director", []) + [texto])[-NOTAS_GUARDADAS:]


def _id(m: dict, prefijo: str, clave: str) -> str:
    """Ids que no se repiten aunque se cierren hilos (se lleva la cuenta en la memoria)."""
    cuenta = m.setdefault("contadores", {})
    if clave not in cuenta:
        cuenta[clave] = len(m["hilos_abiertos"] if clave == "hilos" else m["semillas"])
    cuenta[clave] += 1
    return f"{prefijo}{cuenta[clave]}"


# --- final por abandono --------------------------------------------------------------------------------------------

def final_abandono(llm, partida: dict, veces: int, idioma: str = "en") -> dict | None:
    """El jugador ha dejado de contestar: el personaje ha vuelto `veces` veces sin nada nuevo. El Director decide
    cómo acaba sin él (le rescatan, se va por su cuenta, se despide porque se muere…), entre los finales que permite
    la historia, sin mirar el reloj narrativo. Lo deja en estado["final"] (lo vive el evento «final»)."""
    b, e, m = partida["biblia"], partida["estado"], partida["memoria"]
    tipos = list(b.get("tipos_final") or ["final_abierto"])
    if not b["brief"].get("puede_morir", True) and "muerte" in tipos:
        tipos.remove("muerte")
    tx = prompts.textos(idioma)
    estado = {k: e[k] for k in ("hora_mundo", "ubicacion", "actividad", "salud", "heridas", "recursos", "inventario",
                                "objetivo_tramo") if k in e}
    usuario = prompts.t(
        tx["final_abandono"], veces=veces, tipos=", ".join(tipos),
        biblia=json.dumps({k: b.get(k) for k in ("premisa", "objetivo_final", "reglas_mundo", "lugares", "personaje",
                                                 "papel_jugador")}, ensure_ascii=False, indent=1),
        estado=json.dumps(estado, ensure_ascii=False), hechos=_lista(m["hechos"][-20:]),
        resumen=m.get("resumen") or tx["sin_resumen"], conversacion=personaje.conversacion(partida, idioma, 30))
    esquema = esquemas.obj({"tipo": {"type": "string", "enum": tipos}, "motivo": esquemas.texto(10, 600),
                            "escena": esquemas.texto(20, 1200)})
    r = idioma_mod.llamar(llm, [{"role": "system", "content": prompts.cargar(idioma, "director")},
                                {"role": "user", "content": usuario}], esquema, idioma,
                          tx["recordatorio_idioma_director"], pensar=True, nombre="final_abandono")
    if not r.datos:
        return None
    e["final"] = dict(r.datos, dia=e.get("dia_partida", 1), abandono=True)
    return e["final"]


# --- resumen acumulado -----------------------------------------------------------------------------------------------

def resumir(llm, partida: dict, nuevos: list[dict], idioma: str = "en") -> str | None:
    """Rehace el resumen con el anterior y los mensajes nuevos ([{autor, texto, hora}]). Solo lo que se dijo:
    el Personaje lo ve, así que no puede llevar secretos ni notas del Director."""
    tx = prompts.textos(idioma)
    nombre = partida["biblia"]["personaje"]["nombre"].split()[0]
    lineas = "\n".join(f"[{x['hora']}] {nombre if x['autor'] == 'personaje' else tx['jugador_nombre']}: {x['texto']}"
                       for x in nuevos)
    usuario = prompts.rellenar(idioma, "resumen", nombre=partida["biblia"]["personaje"]["nombre"],
                               resumen=partida["memoria"].get("resumen") or tx["sin_resumen"], mensajes=lineas)
    r = idioma_mod.llamar(llm, [{"role": "system", "content": prompts.cargar(idioma, "director")},
                                {"role": "user", "content": usuario}], esquemas.RESUMEN, idioma,
                          tx["recordatorio_idioma_director"], pensar=False, nombre="resumen", max_tokens=2000)
    return (r.datos or {}).get("resumen")
