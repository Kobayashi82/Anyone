"""Generación de la biblia por pasos: premisa → mundo → personaje → canal → situación, autorrevisión del Director
(y, si falla algo, se rehacen esos pasos una vez) y primer mensaje del Personaje.

`llm(mensajes, esquema, pensar=..., nombre=...)` devuelve un objeto con `.datos` (dict); en el PC es pc.llm.Bonsai.
"""

from __future__ import annotations

import json
from typing import Callable

from comun import esquemas, personaje, prompts
from comun.tablas import Brief, Semilla

ESQUEMA_PASO = {
    "premisa": esquemas.PREMISA,
    "mundo": esquemas.MUNDO,
    "personaje": esquemas.PERSONAJE,
    "canal": esquemas.CANAL,
    "situacion": esquemas.SITUACION,
}


def texto_semilla(semilla: Semilla, idioma: str) -> str:
    et = prompts.textos(idioma)["semilla"]
    return "\n".join(f"- {et[k]}: {v}" for k, v in semilla.a_dict().items())


def texto_brief(brief: Brief, idioma: str) -> str:
    et = prompts.textos(idioma)["brief"]
    return "\n".join([
        f"- {et['texto']}: {brief.texto or et['vacio']}",
        f"- {et['tono']}: {brief.tono}",
        f"- {et['puede_morir']}: {et['si'] if brief.puede_morir else et['no']}",
        f"- {et['duracion']}: " + prompts.t(et["dias"], min=brief.duracion_min_dias, max=brief.duracion_max_dias),
    ])


def _contexto(semilla: Semilla, brief: Brief, partes: dict, idioma: str) -> str:
    hasta_ahora = json.dumps(partes, ensure_ascii=False, indent=1) if partes else "{}"
    dias = prompts.t(prompts.textos(idioma)["brief"]["dias"], min=brief.duracion_min_dias, max=brief.duracion_max_dias)
    return prompts.rellenar(idioma, "biblia_contexto", semilla=texto_semilla(semilla, idioma),
                            brief=texto_brief(brief, idioma), hasta_ahora=hasta_ahora, dias=dias)


def _director(idioma: str, usuario: str) -> list[dict]:
    return [{"role": "system", "content": prompts.cargar(idioma, "director")}, {"role": "user", "content": usuario}]


def generar(llm: Callable, semilla: Semilla, brief: Brief, idioma: str = "en", *, revisar: bool = True,
            primer_mensaje: bool = True, pensar_pasos: bool = False) -> dict:
    partes: dict[str, dict] = {}
    for paso in esquemas.PASOS:
        partes[paso] = _paso(llm, paso, semilla, brief, partes, idioma, pensar=pensar_pasos)

    revisiones = []
    rehechos: list[str] = []
    if revisar:
        rev = _revisar(llm, semilla, brief, partes, idioma)
        revisiones.append(rev)
        if rev.get("pasos_a_rehacer"):
            rehechos = [p for p in esquemas.PASOS if p in rev["pasos_a_rehacer"]]
            for paso in rehechos:
                partes[paso] = _paso(llm, paso, semilla, brief, partes, idioma, rev.get("instrucciones", ""),
                                     pensar=pensar_pasos)
            revisiones.append(_revisar(llm, semilla, brief, partes, idioma))

    biblia, estado, memoria = montar(semilla, brief, partes)
    partida = {"biblia": biblia, "estado": estado, "memoria": memoria, "revisiones": revisiones,
               "rehechos": rehechos, "conversacion": []}
    if primer_mensaje:
        suceso = prompts.textos(idioma)["primer_mensaje"]
        r = personaje.turno(llm, partida, suceso, idioma)
        partida["primera_respuesta"] = r.datos
    return partida


def _paso(llm, paso, semilla, brief, partes, idioma, instrucciones: str = "", *, pensar: bool = True) -> dict:
    # al rehacer, la versión anterior del paso va en el contexto (junto a las notas de la revisión)
    usuario = prompts.rellenar(idioma, f"biblia_{paso}", contexto=_contexto(semilla, brief, partes, idioma))
    if instrucciones:
        usuario += "\n" + prompts.rellenar(idioma, "biblia_rehacer", instrucciones=instrucciones)
    return llm(_director(idioma, usuario), ESQUEMA_PASO[paso], pensar=pensar, nombre=paso).datos


def _revisar(llm, semilla, brief, partes, idioma) -> dict:
    usuario = prompts.rellenar(idioma, "biblia_revision", contexto=_contexto(semilla, brief, partes, idioma))
    return llm(_director(idioma, usuario), esquemas.REVISION, pensar=True, nombre="revision").datos


def montar(semilla: Semilla, brief: Brief, partes: dict) -> tuple[dict, dict, dict]:
    """De los pasos a la biblia, el estado del mundo y la memoria narrativa (con ids puestos por el código)."""
    pr, mu, pe, ca, si = (partes[p] for p in esquemas.PASOS)
    tipos_final = list(mu["tipos_final"])
    if not brief.puede_morir and "muerte" in tipos_final:
        tipos_final.remove("muerte")
    biblia = {
        "titulo": pr["titulo"],
        "semilla": semilla.a_dict(),
        "brief": brief.a_dict(),
        "premisa": pr["premisa"],
        "objetivo_final": pr["objetivo_final"],
        "reglas_mundo": mu["reglas_mundo"],
        "lugares": mu["lugares"],
        "secretos": [{"id": f"s{i}", "vago": s, "concretado": None, "revelado": False}
                     for i, s in enumerate(mu["secretos"], 1)],
        "tipos_final": tipos_final,
        "personaje": pe,
        "canal": ca["canal"],
        "papel_jugador": ca["papel_jugador"],
        "como_contacto": ca["como_contacto"],
    }
    estado = {
        "hora_mundo": si["hora_mundo"],
        "dia_partida": 1,
        "ubicacion": si["ubicacion"],
        "en_comunicador": True,
        "actividad": si["actividad"],
        "salud": si["salud"],
        "heridas": [dict(h, desde_dia=1) for h in si["heridas"]],
        "recursos": {r["nombre"]: {"cantidad": r["cantidad"], "unidad": r["unidad"]} for r in si["recursos"]},
        "inventario": list(si["inventario"]),
        "objetivo_tramo": si["objetivo_tramo"],
        "tension": si["tension"],
        "minutos_en_comunicador": 0,
        "dias_sin_evento": 0,
        "finalizada": False,
        "final": None,
    }
    memoria = {
        "hechos": list(si["hechos"]),
        "hilos_abiertos": [{"id": f"h{i}", "texto": h, "desde_dia": 1} for i, h in enumerate(si["hilos_abiertos"], 1)],
        "semillas": [{"id": f"p{i}", "texto": s, "plantada_dia": 1, "usada": False}
                     for i, s in enumerate(si["semillas"], 1)],
        "resumen": "",
    }
    return biblia, estado, memoria
