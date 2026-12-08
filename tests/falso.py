"""LLM falso: devuelve un ejemplo mínimo que cumple el esquema (y deja cambiar respuestas por nombre)."""

from types import SimpleNamespace


def ejemplo(esq: dict, nombre: str = "x"):
    if "anyOf" in esq:
        return None
    if "enum" in esq:
        return esq["enum"][0]
    t = esq["type"]
    if t == "object":
        return {k: ejemplo(v, k) for k, v in esq["properties"].items() if k in esq["required"]}
    if t == "array":
        return [ejemplo(esq["items"], nombre) for _ in range(esq.get("minItems", 0))]
    if t == "string":
        if "pattern" in esq:
            return "21:30"
        return (nombre + " " * 200)[: max(esq.get("minLength", 1), len(nombre))].ljust(esq.get("minLength", 1), ".")
    if t == "integer":
        return max(esq.get("minimum", 0), min(esq.get("maximum", 50), 50))
    if t == "number":
        return 2
    if t == "boolean":
        return True
    raise ValueError(t)


class LLMFalso:
    def __init__(self, respuestas: dict | None = None):
        self.respuestas = respuestas or {}   # nombre -> lista de datos (se consumen en orden) o función(esquema)
        self.llamadas = []

    def __call__(self, mensajes, esquema, *, pensar, nombre="respuesta", **kw):
        self.llamadas.append(SimpleNamespace(mensajes=mensajes, esquema=esquema, pensar=pensar, nombre=nombre))
        r = self.respuestas.get(nombre)
        if isinstance(r, list) and r:
            datos = r.pop(0)
        elif callable(r):
            datos = r(esquema)
        else:
            datos = ejemplo(esquema, nombre)
        return SimpleNamespace(datos=datos)
