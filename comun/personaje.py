"""El Personaje: qué ve (nunca los secretos ni las notas del Director), cómo se le pide un turno y cómo aplica el
código los cambios que propone.

Una partida es un dict con biblia, estado, memoria y conversacion ([{autor: personaje|jugador|sistema, texto, hora}]).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from comun import esquemas, prompts
from comun import idioma as idioma_mod

MENSAJES_EN_CONTEXTO = 60
REPETIDO = 0.85        # frases así de parecidas a una que ya mandó se quitan
FRASE_MIN = 15         # las frases cortas («Okay.», «Yes, go.») se pueden repetir
ANTERIORES = 20        # contra cuántos mensajes suyos se compara


def _lista(cosas: list[str], ninguna: str) -> str:
    return "\n".join(f"- {c}" for c in cosas) if cosas else ninguna


def ficha(biblia: dict, idioma: str = "en") -> str:
    p = biblia["personaje"]
    return prompts.t(prompts.textos(idioma)["ficha"], nombre=p["nombre"], edad=p["edad"], oficio=p["oficio"],
                     origen=p["origen"], rasgo=p["rasgo"], defecto=p["defecto"], trasfondo=p["trasfondo"],
                     sabe=_lista(p["sabe"], "-"))


def mensajes_turno(partida: dict, suceso: str, idioma: str = "en", mecanica: str = "", nivel: int = 0) -> list[dict]:
    """nivel: 0 normal, 1 toca cerrar la sesión, 2 tiene que irse ya (ver comun/guia.py)."""
    from comun import guia
    b, e, m = partida["biblia"], partida["estado"], partida["memoria"]
    tx = prompts.textos(idioma)
    p = b["personaje"]
    canal = b["canal"]
    sistema = prompts.rellenar(
        idioma, "personaje", nombre=p["nombre"],
        canal=f"{canal['tipo']} ({canal['donde_funciona']}; " + "; ".join(canal["limitaciones"]) + ")",
        ficha=ficha(b, idioma), voz=p["voz"], ejemplos=_lista(p["ejemplos_voz"], "-"))
    if canal.get("limite_caracteres"):
        sistema += "\n- " + prompts.t(tx["limite_caracteres"], limite=canal["limite_caracteres"])
    g = m.get("guia")
    if g:
        sistema += "\n" + guia.para_sistema(g, idioma)
        texto_guia = guia.para_turno(g, nivel, idioma) + "\n"
    else:
        texto_guia = {0: "", 1: tx["sesion_cerrar"] + "\n", 2: tx["sesion_forzar"] + "\n"}[nivel]
    usuario = prompts.rellenar(
        idioma, "personaje_turno", nombre=p["nombre"],
        hora=e["hora_mundo"], ubicacion=e["ubicacion"], actividad=e["actividad"], salud=e["salud"],
        heridas=", ".join(_herida(h, tx) for h in e["heridas"]) or tx["ninguna"],
        recursos=", ".join(f"{k}: {_num(v['cantidad'])} {v['unidad']}" for k, v in e["recursos"].items())
        or tx["ninguna"],
        inventario=", ".join(e["inventario"]) or tx["ninguna"],
        objetivo=e["objetivo_tramo"],
        minutos_comunicador=e.get("minutos_en_comunicador", 0),
        hechos=_lista(m["hechos"], tx["ninguna"]),
        reglas=_lista(b["reglas_mundo"], "-"),
        papel=b["papel_jugador"],
        resumen=m.get("resumen") or tx["sin_resumen"],
        conversacion=conversacion(partida, idioma),
        suceso=suceso,
        guia=texto_guia)
    if mecanica == "mensajes":
        usuario += "\n" + tx["dispositivo_encendido"]
    return [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]


def _herida(h: dict, tx: dict) -> str:
    tendencia = tx["tendencia"].get(h.get("tendencia", ""), "")
    return f"{h['tipo']} ({h['efecto']}" + (f"; {tendencia})" if tendencia else ")")


def conversacion(partida: dict, idioma: str = "en", ultimos: int = MENSAJES_EN_CONTEXTO) -> str:
    tx = prompts.textos(idioma)
    nombre = partida["biblia"]["personaje"]["nombre"].split()[0]
    lineas = []
    for msg in [m for m in partida["conversacion"] if m["autor"] != "sistema"][-ultimos:]:
        quien = {"personaje": nombre, "jugador": tx["jugador_nombre"]}.get(msg["autor"], tx["sistema_nombre"])
        lineas.append(f"[{msg['hora']}] {quien}: {msg['texto']}")
    return "\n".join(lineas) or tx["sin_conversacion"]


def turno(llm, partida: dict, suceso: str, idioma: str = "en", mecanica: str = "", nivel: int = 0):
    """Pide un turno al Personaje y lo aplica a la partida. Devuelve el resultado del llm.
    mecanica: la del canal; con «mensajes», al irse dice si deja el dispositivo encendido (recibe mensajes).
    nivel: 0 normal, 1 toca cerrar la sesión, 2 tiene que irse en este turno (el esquema lo obliga)."""
    e = partida["estado"]
    limite = (partida["biblia"].get("canal") or {}).get("limite_caracteres") or 0
    esquema = esquemas.respuesta_personaje(list(e["recursos"]), e["inventario"], limite,
                                           dispositivo=mecanica == "mensajes", irse=nivel >= 2,
                                           decision=bool(partida["memoria"].get("guia")))
    tx = prompts.textos(idioma)
    mensajes = mensajes_turno(partida, suceso, idioma, mecanica, nivel)
    anteriores = [m["texto"] for m in partida["conversacion"] if m["autor"] == "personaje"][-ANTERIORES:]
    for intento in range(2):
        r = idioma_mod.llamar(llm, mensajes, esquema, idioma, tx["recordatorio_idioma"],
                              texto_de=lambda d: " ".join(m["texto"] for m in d.get("mensajes", [])),
                              pensar=False, nombre="personaje", max_tokens=1500)
        if not r.datos:
            break
        quitadas = sin_repetir(r.datos, anteriores)
        if intento:
            break
        if not r.datos.get("mensajes"):  # todo lo que dijo ya lo había dicho
            aviso = tx["repetido"]
        elif r.datos.get("siguiente_despertar") and pregunta_al_irse(r.datos):  # se va preguntando algo
            aviso = tx["irse_pregunta"]
        else:
            break
        # Una vez más, avisándole
        mensajes = mensajes[:-1] + [{"role": "user", "content": mensajes[-1]["content"] + "\n\n" + aviso}]
    r.avisos = aplicar(partida, r.datos) if r.datos else ["respuesta vacía"]
    if r.datos and quitadas:
        r.avisos.append(f"{quitadas} frases repetidas quitadas")
    return r


def pregunta_al_irse(datos: dict) -> bool:
    """¿Su último mensaje acaba en pregunta? Al irse no puede: el jugador no puede contestarle hasta que vuelva."""
    msgs = datos.get("mensajes") or []
    return bool(msgs) and msgs[-1]["texto"].rstrip().rstrip("\"'”’)").endswith("?")


def _frases(texto: str) -> list[str]:
    return [f for f in re.split(r"(?<=[.!?…])\s+|\n+", texto.strip()) if f]


def _normal_frase(f: str) -> str:
    return re.sub(r"[^a-z0-9% ]", "", f.lower().replace("'", "").replace("’", ""))


def sin_repetir(datos: dict, anteriores: list[str]) -> int:
    """Quita de los mensajes las frases (largas) casi iguales a otras que ya mandó; un mensaje que se queda vacío
    desaparece. Devuelve cuántas frases quitó."""
    vistas = [_normal_frase(f) for t in anteriores for f in _frases(t) if len(f) >= FRASE_MIN]
    quitadas = 0
    nuevos = []
    for m in datos.get("mensajes", []):
        quedan = []
        for f in _frases(m["texto"]):
            n = _normal_frase(f)
            if len(f) >= FRASE_MIN and any(SequenceMatcher(None, n, v).ratio() >= REPETIDO for v in vistas):
                quitadas += 1
                continue
            quedan.append(f)
            if len(f) >= FRASE_MIN:
                vistas.append(n)  # tampoco dos veces en el mismo turno
        if quedan:
            nuevos.append(dict(m, texto=m["texto"] if len(quedan) == len(_frases(m["texto"])) else " ".join(quedan)))
    datos["mensajes"] = nuevos
    return quitadas


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def _sumar_minutos(hora: str, minutos: int) -> tuple[str, int]:
    """Devuelve la nueva hora y cuántos días han pasado."""
    h, m = (int(x) for x in hora.split(":"))
    total = h * 60 + m + minutos
    return f"{total // 60 % 24:02d}:{total % 60:02d}", total // 1440


def avanzar(partida: dict, minutos: int):
    e = partida["estado"]
    e["hora_mundo"], dias = _sumar_minutos(e["hora_mundo"], minutos)
    e["dia_partida"] += dias
    if e.get("en_comunicador"):
        e["minutos_en_comunicador"] = e.get("minutos_en_comunicador", 0) + minutos


def aplicar(partida: dict, r: dict) -> list[str]:
    """Aplica la respuesta del Personaje. El código valida: devuelve los avisos de lo que no se aplicó."""
    e, m = partida["estado"], partida["memoria"]
    avisos = []
    hora = e["hora_mundo"]
    segundos = 0
    for msg in r.get("mensajes", []):
        segundos += msg.get("retraso_seg", 0)
        partida["conversacion"].append({"autor": "personaje", "texto": msg["texto"],
                                        "hora": _sumar_minutos(hora, segundos // 60)[0]})
    if segundos >= 60:
        avanzar(partida, segundos // 60)

    c = r.get("cambios_estado") or {}
    for k in ("ubicacion", "actividad"):
        if c.get(k):
            e[k] = c[k]
    if "salud_cambio" in c:
        e["salud"] = max(0, min(100, e["salud"] + c["salud_cambio"]))
    for h in c.get("heridas_nuevas", []):
        e["heridas"].append(dict(h, desde_dia=e["dia_partida"]))
    for rc in c.get("recursos_cambio", []):
        recurso = _buscar(e["recursos"], rc["nombre"])
        if recurso is None:
            avisos.append(f"recurso desconocido: {rc['nombre']}")
            continue
        nuevo = e["recursos"][recurso]["cantidad"] + rc["cambio"]
        if nuevo < 0:
            avisos.append(f"{recurso}: no hay tanto ({e['recursos'][recurso]['cantidad']} {rc['cambio']:+g})")
            nuevo = 0
        e["recursos"][recurso]["cantidad"] = nuevo
    for rn in c.get("recursos_nuevos", []):
        if _buscar(e["recursos"], rn["nombre"]) is None:
            e["recursos"][rn["nombre"]] = {"cantidad": rn["cantidad"], "unidad": rn["unidad"]}
    for cosa in c.get("inventario_menos", []):
        i = _indice(e["inventario"], cosa)
        if i is None:
            avisos.append(f"no tiene: {cosa}")
        else:
            e["inventario"].pop(i)
    e["inventario"].extend(c.get("inventario_mas", []))

    for hecho in r.get("hechos_nuevos", []):
        if hecho not in m["hechos"]:
            m["hechos"].append(hecho)
    g = m.get("guia")
    if g and r.get("decision_planteada"):
        g["planteada"] = True
    e["en_comunicador"] = r.get("siguiente_despertar") is None
    if not e["en_comunicador"]:
        e["minutos_en_comunicador"] = 0
    return avisos


def _normal(x: str) -> str:
    return " ".join(x.lower().replace("_", " ").split())


def _buscar(recursos: dict, nombre: str) -> str | None:
    n = _normal(nombre)
    for k in recursos:
        kn = _normal(k)
        if kn == n or n in kn or kn in n:
            return k
    return None


def _indice(inventario: list[str], cosa: str) -> int | None:
    c = _normal(cosa)
    for i, x in enumerate(inventario):
        xn = _normal(x)
        if xn == c or c in xn or xn in c:
            return i
    return None
