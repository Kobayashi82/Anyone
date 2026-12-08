"""Comprobar en el código que el Personaje escribe en el idioma de la partida.

El jugador puede escribir en el idioma que quiera; el personaje contesta siempre en el de la partida. El modelo a
veces se deja arrastrar (o se pasa al idioma del origen del personaje), así que se mira el texto y, si parece de otro
idioma, se repite la llamada. Basta con contar palabras muy frecuentes: los mensajes son cortos pero tienen varias.
"""

from __future__ import annotations

import re

FRECUENTES = {
    "en": set("""the a an and or but is are was were be been i you he she it we they my your his her its our their me
        him us them this that these those what where when why how who not no yes do does did don't can't i'm it's
        have has had will would can could should of to in on at for with from by about there here just so if then
        than up out all some any one""".split()),
    "es": set("""el la los las un una unos unas y o pero es son era eran ser estar está están estoy estás fue yo tú
        usted él ella nosotros ellos mi mis tu tus su sus me te se nos le les lo esto eso esta este qué dónde cuándo
        por porque cómo quién no sí de del al en con para sin sobre hay aquí allí ya muy más que como si entonces
        también todo nada algo""".split()),
}

_PALABRA = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)


def detectar(texto: str, minimo: int = 3) -> str | None:
    """El idioma que más palabras frecuentes tiene, o None si hay muy pocas para decidir."""
    palabras = [p.lower() for p in _PALABRA.findall(texto)]
    cuentas = {idioma: sum(1 for p in palabras if p in frecuentes) for idioma, frecuentes in FRECUENTES.items()}
    mejor = max(cuentas, key=cuentas.get)
    if cuentas[mejor] < minimo:
        return None
    segundo = max((v for k, v in cuentas.items() if k != mejor), default=0)
    return mejor if cuentas[mejor] > segundo else None


def es_otro(texto: str, idioma: str) -> bool:
    """True si el texto está claramente en otro idioma conocido (si no se puede saber, False)."""
    if idioma not in FRECUENTES:
        return False
    d = detectar(texto)
    return d is not None and d != idioma


REINTENTOS = 2  # si sigue en otro idioma, se queda la última respuesta (y queda anotado en r.otro_idioma)


def textos(datos) -> str:
    """Todos los textos de una respuesta JSON, juntos (para mirar su idioma)."""
    if isinstance(datos, str):
        return datos
    if isinstance(datos, dict):
        return " ".join(textos(v) for v in datos.values())
    if isinstance(datos, list):
        return " ".join(textos(v) for v in datos)
    return ""


def llamar(llm, mensajes: list[dict], esquema: dict, idioma: str, recordatorio: str, *, texto_de=None, **kw):
    """Llama al modelo y, si contesta en otro idioma, repite la llamada con un recordatorio al final del último
    mensaje (hasta REINTENTOS veces). texto_de(datos) dice qué texto mirar (por defecto, todo)."""
    texto_de = texto_de or textos
    otro = 0
    while True:
        r = llm(mensajes, esquema, **kw)
        if not es_otro(texto_de(r.datos or {}), idioma) or otro >= REINTENTOS:
            break
        otro += 1
        if otro == 1:
            mensajes = mensajes[:-1] + [{"role": "user", "content": mensajes[-1]["content"] + "\n\n" + recordatorio}]
    r.otro_idioma = otro
    return r
