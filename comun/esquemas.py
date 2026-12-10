"""Esquemas JSON de lo que devuelve el modelo (llama-server los aplica con response_format: la salida siempre los
cumple). Las claves van en español y no dependen del idioma de la partida; los valores, en el idioma de la partida."""

from __future__ import annotations


def texto(min_len: int = 1, max_len: int | None = None) -> dict:
    d = {"type": "string", "minLength": min_len}
    if max_len:
        d["maxLength"] = max_len
    return d


def lista(items: dict, minimo: int = 0, maximo: int | None = None) -> dict:
    d = {"type": "array", "items": items, "minItems": minimo}
    if maximo is not None:
        d["maxItems"] = maximo
    return d


def entero(minimo: int, maximo: int) -> dict:
    return {"type": "integer", "minimum": minimo, "maximum": maximo}


def obj(propiedades: dict, opcionales: tuple[str, ...] = ()) -> dict:
    return {"type": "object", "properties": propiedades,
            "required": [k for k in propiedades if k not in opcionales], "additionalProperties": False}


def o_nulo(esquema: dict) -> dict:
    return {"anyOf": [esquema, {"type": "null"}]}


# Cómo funciona el comunicador (lo usa el código): mensajes = se guardan hasta que el dispositivo los recibe y el
# personaje los lee (móvil, mensajero por satélite, buscapersonas); terminal = se quedan en un equipo fijo hasta que
# vuelve a él; directo = solo llegan si hay alguien escuchando en ese momento (radio).
MECANICAS = ["mensajes", "terminal", "directo"]
TIPOS_FINAL = ["rescate", "salvarse_solo", "muerte", "final_abierto", "agridulce"]
RIESGOS = ["bajo", "medio", "alto"]

# --- Biblia, por pasos -------------------------------------------------------------------------------------------

PREMISA = obj({
    "titulo": texto(2, 120),
    "premisa": texto(80, 2700),
    "objetivo_final": texto(5, 600),
})

MUNDO = obj({
    "reglas_mundo": lista(texto(5, 660), 3, 6),
    "lugares": lista(obj({"nombre": texto(2, 120), "descripcion": texto(10, 900),
                          "descripcion_visual": texto(10, 900)}), 2, 5),
    "secretos": lista(texto(5, 600), 1, 2),
    "tipos_final": lista({"type": "string", "enum": TIPOS_FINAL}, 2, 4),
})

PERSONAJE = obj({
    "nombre": texto(2, 120),
    "oficio": texto(2, 160),
    "edad": entero(10, 95),
    "origen": texto(2, 160),
    "rasgo": texto(2, 160),
    "defecto": texto(2, 160),
    "trasfondo": texto(40, 1800),
    "voz": texto(20, 1200),
    "ejemplos_voz": lista(texto(2, 600), 3, 5),
    "descripcion_visual": texto(20, 1200),
    "sabe": lista(texto(5, 600), 2, 6),
})

CANAL = obj({
    "canal": obj({
        "tipo": texto(5, 450),
        "donde_funciona": texto(5, 600),
        "limitaciones": lista(texto(5, 480), 2, 4),
        "mecanica": {"type": "string", "enum": MECANICAS},
        "limite_caracteres": entero(0, 2000),
    }),
    "papel_jugador": texto(10, 900),
    "como_contacto": texto(10, 1200),
})

SITUACION = obj({
    "hora_mundo": {"type": "string", "pattern": "^([01][0-9]|2[0-3]):[0-5][0-9]$"},
    "ubicacion": texto(2, 160),
    "en_comunicador": {"type": "boolean"},
    "actividad": texto(2, 360),
    "salud": entero(10, 100),
    "heridas": lista(obj({"tipo": texto(3, 160), "efecto": texto(3, 480)}), 0, 3),
    "recursos": lista(obj({"nombre": texto(2, 120), "cantidad": {"type": "number", "minimum": 0},
                           "unidad": texto(1, 120)}), 1, 6),
    "inventario": lista(texto(2, 120), 1, 10),
    "objetivo_tramo": texto(5, 600),
    "hechos": lista(texto(5, 600), 3, 8),
    "hilos_abiertos": lista(texto(5, 600), 1, 3),
    "semillas": lista(texto(5, 600), 1, 3),
    "tension": entero(0, 5),
})

PREGUNTAS_REVISION = [
    "objetivo_claro",       # ¿El objetivo final es claro y concreto?
    "no_en_dos_dias",       # ¿Es imposible resolverlo en uno o dos días sin trabajo?
    "canal_limitado",       # ¿El comunicador tiene limitaciones que dan juego?
    "creible",              # ¿Todo es creíble según las reglas del mundo y el nivel de realismo?
    "coherente",            # ¿Las partes encajan entre sí (personaje, lugar, canal, situación)?
    "personaje_vivo",       # ¿El personaje tiene voz propia y no es un tópico?
    "respeta_brief",        # ¿Respeta el brief del jugador?
]
PASOS = ["premisa", "mundo", "personaje", "canal", "situacion"]

REVISION = obj({
    "comprobaciones": obj({p: obj({"ok": {"type": "boolean"}, "problema": texto(0, 900)})
                           for p in PREGUNTAS_REVISION}),
    "notas": lista(texto(10, 600), 0, 6),
})

# --- Personaje ----------------------------------------------------------------------------------------------------

def _nombre(nombres: list[str]) -> dict:
    return {"type": "string", "enum": list(nombres)} if nombres else texto(2, 120)


MENSAJES_MAX = 2  # por turno: normalmente uno (lo pide el prompt); el tope corta las ráfagas


def respuesta_personaje(recursos: list[str], inventario: list[str], limite: int = 0,
                        dispositivo: bool = False, irse: bool = False, decision: bool = False) -> dict:
    """El esquema de cada turno lleva los nombres exactos de los recursos y del inventario: así los cambios siempre
    se pueden aplicar (sin esto el modelo escribe «phone_battery» o «bateria» en vez de «phone battery»).
    dispositivo: al irse, dice si deja el dispositivo encendido y con cobertura (los mensajes le llegan, ✓✓).
    irse: tiene que irse en este turno (siguiente_despertar obligatorio).
    decision: hay guía de sesión; dice si ya le ha puesto la decisión al jugador (decision_planteada)."""
    vuelta = {"en_minutos": entero(5, 1440), "motivo": texto(3, 480), "mensaje_respaldo": texto(3, 1200)}
    if dispositivo:
        vuelta["dispositivo_encendido"] = {"type": "boolean"}
    extra = {"decision_planteada": {"type": "boolean"}} if decision else {}
    return obj({
        # Con límite del canal (SMS: 160), un margen: la gramática corta a media frase si se pasa justo del tope
        "mensajes": lista(obj({"texto": texto(1, int(limite * 1.5) if limite else 1800),
                               "retraso_seg": entero(0, 600)}), 1, MENSAJES_MAX),
        "eleccion": o_nulo(obj({"que": texto(3, 300), "riesgo": {"type": "string", "enum": RIESGOS}})),
        "accion": o_nulo(obj({"descripcion": texto(5, 600), "riesgo": {"type": "string", "enum": RIESGOS}})),
        "cambios_estado": obj({
            "ubicacion": texto(2, 160),
            "actividad": texto(2, 360),
            "salud_cambio": entero(-40, 20),
            "heridas_nuevas": lista(obj({"tipo": texto(3, 160), "efecto": texto(3, 480)}), 0, 2),
            "recursos_cambio": lista(obj({"nombre": _nombre(recursos), "cambio": {"type": "number"}}), 0, 4),
            "recursos_nuevos": lista(obj({"nombre": texto(2, 60), "cantidad": {"type": "number", "minimum": 0},
                                          "unidad": texto(1, 40)}), 0, 2),
            "inventario_mas": lista(texto(2, 120), 0, 4),
            "inventario_menos": lista(_nombre(inventario), 0, 4),
        }, opcionales=("ubicacion", "actividad", "salud_cambio", "heridas_nuevas", "recursos_cambio",
                       "recursos_nuevos", "inventario_mas", "inventario_menos")),
        "hechos_nuevos": lista(texto(5, 600), 0, 3),
        "siguiente_despertar": obj(vuelta) if irse else o_nulo(obj(vuelta)),
        **extra,
    })


# --- Director: revisión durante la partida --------------------------------------------------------------------------

def _ids(ids: list[str], maximo: int) -> dict:
    """Lista de ids existentes (enum); si no hay ninguno, lista vacía obligatoria."""
    if not ids:
        return lista(texto(1, 10), 0, 0)
    return lista({"type": "string", "enum": list(ids)}, 0, min(maximo, len(ids)))


def revision_director(hilos: list[str], secretos: list[str], *, revelables: list[str] = (),
                      semillas: list[str] = (), heridas: list[str] = (), finales: list[str] = (),
                      final_obligado: bool = False, evento_obligado: bool = False) -> dict:
    """Los ids de hilos, secretos, semillas y heridas van como enum: solo puede tocar los que existen. Los finales,
    solo los que permite el código ahora (reglas.finales_permitidos); sin ninguno, el campo no existe.
    final_obligado / evento_obligado: el campo deja de admitir null."""
    evento = obj({"texto": texto(5, 900), "visible_para_personaje": {"type": "boolean"},
                  "cuando_minutos": entero(0, 1440)})
    props = {
        "evento": evento if evento_obligado else o_nulo(evento),
        "objetivo_tramo": texto(5, 600),
        "hilos_nuevos": lista(texto(5, 400), 0, 2),
        "hilos_cerrados": _ids(hilos, 3),
        "semillas_nuevas": lista(texto(5, 400), 0, 2),
        "semillas_usadas": _ids(semillas, 2),
        "secretos_concretados": lista(obj({"id": {"type": "string", "enum": list(secretos)},
                                           "concretado": texto(5, 600)}), 0, 1) if secretos else lista(texto(1, 10), 0, 0),
        "secretos_revelados": _ids(revelables, 1),
        "heridas": lista(obj({"tipo": {"type": "string", "enum": list(heridas)},
                              "tendencia": {"type": "string", "enum": TENDENCIAS_HERIDA},
                              "efecto": texto(3, 480)}), 0, len(heridas)) if heridas else lista(texto(1, 10), 0, 0),
        "hechos_nuevos": lista(texto(5, 400), 0, 3),
        "tension": entero(0, 5),
        "notas_internas": texto(0, 1200),
    }
    if finales:
        final = obj({"tipo": {"type": "string", "enum": list(finales)}, "motivo": texto(10, 600),
                     "escena": texto(20, 1200)})
        props["final"] = final if final_obligado else o_nulo(final)
    return obj(props)


TENDENCIAS_HERIDA = ["mejora", "estable", "empeora", "curada"]

RESUMEN = obj({"resumen": texto(50, 4000)})
