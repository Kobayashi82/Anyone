"""El Director durante la partida: revisa cada cierto tiempo, fija el objetivo del tramo, abre y cierra hilos,
siembra, concreta secretos y, si hace falta, provoca un evento en el mundo. El código aplica lo que propone.
(Los finales y el reloj narrativo completo llegan en la fase 3.)"""

from __future__ import annotations

import json

from comun import esquemas, idioma as idioma_mod, personaje, prompts

NOTAS_GUARDADAS = 5


def _lista(cosas: list[str], ninguna: str = "-") -> str:
    return "\n".join(f"- {c}" for c in cosas) if cosas else ninguna


def mensajes(partida: dict, idioma: str = "en") -> list[dict]:
    b, e, m = partida["biblia"], partida["estado"], partida["memoria"]
    biblia = {k: v for k, v in b.items() if k not in ("notas_revision", "semilla")}
    estado = {k: e[k] for k in ("hora_mundo", "ubicacion", "en_comunicador", "actividad", "salud", "heridas",
                                "recursos", "inventario", "objetivo_tramo", "tension") if k in e}
    usuario = prompts.rellenar(
        idioma, "director_revision",
        biblia=json.dumps(biblia, ensure_ascii=False, indent=1),
        notas_revision=_lista(b.get("notas_revision", [])),
        dia=e.get("dia_partida", 1), min_dias=b["brief"]["duracion_min_dias"], max_dias=b["brief"]["duracion_max_dias"],
        estado=json.dumps(estado, ensure_ascii=False),
        hechos=_lista(m["hechos"]),
        hilos=_lista([f"{h['id']}: {h['texto']}" for h in m["hilos_abiertos"]]),
        semillas=_lista([f"{s['id']}: {s['texto']}" for s in m["semillas"] if not s.get("usada")]),
        notas_director=_lista(m.get("notas_director", [])),
        conversacion=personaje.conversacion(partida, idioma, ultimos=40))
    return [{"role": "system", "content": prompts.cargar(idioma, "director")}, {"role": "user", "content": usuario}]


def revisar(llm, partida: dict, idioma: str = "en") -> dict | None:
    """Pide la revisión y la aplica a la partida. Devuelve el evento propuesto (o None)."""
    m = partida["memoria"]
    hilos = [h["id"] for h in m["hilos_abiertos"]]
    secretos = [s["id"] for s in partida["biblia"]["secretos"] if not s.get("concretado")]
    r = idioma_mod.llamar(llm, mensajes(partida, idioma), esquemas.revision_director(hilos, secretos), idioma,
                          prompts.textos(idioma)["recordatorio_idioma_director"], pensar=True, nombre="director")
    if not r.datos:
        return None
    aplicar(partida, r.datos)
    return r.datos.get("evento")


def aplicar(partida: dict, d: dict):
    b, e, m = partida["biblia"], partida["estado"], partida["memoria"]
    dia = e.get("dia_partida", 1)
    e["objetivo_tramo"] = d.get("objetivo_tramo") or e["objetivo_tramo"]
    e["tension"] = d.get("tension", e.get("tension", 0))
    cerrados = set(d.get("hilos_cerrados", []))
    m["hilos_abiertos"] = [h for h in m["hilos_abiertos"] if h["id"] not in cerrados]
    for texto in d.get("hilos_nuevos", []):
        m["hilos_abiertos"].append({"id": _id(m, "h", "hilos"), "texto": texto, "desde_dia": dia})
    for texto in d.get("semillas_nuevas", []):
        m["semillas"].append({"id": _id(m, "p", "semillas"), "texto": texto, "plantada_dia": dia, "usada": False})
    for sc in d.get("secretos_concretados", []):
        for s in b["secretos"]:
            if s["id"] == sc["id"] and not s.get("concretado"):
                s["concretado"] = sc["concretado"]
    for h in d.get("hechos_nuevos", []):
        if h not in m["hechos"]:
            m["hechos"].append(h)
    if d.get("notas_internas"):
        m["notas_director"] = (m.get("notas_director", []) + [d["notas_internas"]])[-NOTAS_GUARDADAS:]


def _id(m: dict, prefijo: str, clave: str) -> str:
    """Ids que no se repiten aunque se cierren hilos (se lleva la cuenta en la memoria)."""
    cuenta = m.setdefault("contadores", {})
    if clave not in cuenta:
        cuenta[clave] = len(m["hilos_abiertos"] if clave == "hilos" else m["semillas"])
    cuenta[clave] += 1
    return f"{prefijo}{cuenta[clave]}"
