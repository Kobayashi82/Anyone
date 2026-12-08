"""Las reglas de la historia que aplica el código, no el modelo: reloj narrativo, qué finales se permiten, la muerte
que avisa antes, el control de tensión y cómo evolucionan las heridas.

- Reloj (días de la partida frente a la duración del brief):
  antes del mínimo, ningún final salvo la muerte por una mala decisión (fallo en una acción de riesgo alto);
  entre el mínimo y el máximo, el final llega cuando el Director ve sus condiciones cumplidas;
  pasado el máximo, el Director tiene que llevar la historia a un final, y DIAS_GRACIA días después está obligado.
- Muerte: solo si el brief la permite, la salud está en peligro (≤ PELIGRO_SALUD) y el personaje lleva al menos
  TURNOS_AVISO turnos mostrándolo. Si no, la salud no baja de 1.
- Tensión: muchas revisiones tranquilas obligan al Director a complicar las cosas; muchas tensas, a dar un respiro.
- Heridas: el Director dice si cada una mejora, sigue igual, empeora o se cura; las que empeoran quitan salud con el
  tiempo del mundo.
"""

from __future__ import annotations

PELIGRO_SALUD = 25          # por debajo, el personaje está en peligro (y lo nota)
TURNOS_AVISO = 2            # turnos en peligro antes de que la muerte sea posible
DIAS_GRACIA = 2             # pasado el máximo, días hasta que el final es obligatorio
REVISIONES_CALMA = 2        # revisiones seguidas con tensión ≤ 1 → hay que complicar
REVISIONES_AGOBIO = 3       # revisiones seguidas con tensión ≥ 4 → hay que dar un respiro
DIAS_SIN_EVENTO = 2         # días sin ningún evento del Director → hay que complicar
DRENAJE_DIA = 12            # salud que quita al día (del mundo) cada herida que empeora


def _brief(partida: dict) -> dict:
    return partida["biblia"]["brief"]


def fase(partida: dict) -> str:
    """antes (del mínimo) | entre | pasado (del máximo) | obligado (pasado el máximo + gracia)."""
    b, dia = _brief(partida), partida["estado"].get("dia_partida", 1)
    if dia < b["duracion_min_dias"]:
        return "antes"
    if dia <= b["duracion_max_dias"]:
        return "entre"
    return "obligado" if dia > b["duracion_max_dias"] + DIAS_GRACIA else "pasado"


def _mala_decision(e: dict) -> bool:
    t = e.get("ultima_tirada") or {}
    return t.get("riesgo") == "alto" and t.get("resultado") == "fallo"


def muerte_posible(partida: dict) -> bool:
    """¿Puede morir ya? Solo avisando antes, y antes del mínimo solo tras una mala decisión."""
    e = partida["estado"]
    if not _brief(partida).get("puede_morir", True):
        return False
    if not e.get("en_peligro") or e.get("peligro_turnos", 0) < TURNOS_AVISO or e["salud"] > PELIGRO_SALUD:
        return False
    return fase(partida) != "antes" or _mala_decision(e)


def tipos_final(partida: dict) -> list[str]:
    tipos = list(partida["biblia"].get("tipos_final") or [])
    if _brief(partida).get("puede_morir", True) and "muerte" not in tipos:
        tipos.append("muerte")  # si el brief lo permite, morir siempre es posible (con aviso)
    return tipos


def finales_permitidos(partida: dict) -> list[str]:
    e = partida["estado"]
    if e.get("finalizada") or e.get("final"):
        return []
    if e.get("muriendo"):
        return ["muerte"]  # nada de rescates en el último segundo
    muerte = muerte_posible(partida)
    if fase(partida) == "antes":
        return ["muerte"] if muerte else []
    return [t for t in tipos_final(partida) if t != "muerte" or muerte]


def final_obligado(partida: dict) -> bool:
    """El Director tiene que dar un final en esta revisión (pasado el máximo + gracia, o se está muriendo)."""
    e = partida["estado"]
    if not finales_permitidos(partida):
        return False
    return fase(partida) == "obligado" or bool(e.get("muriendo"))


def validar_final(partida: dict, final: dict | None) -> str | None:
    """None si el final vale; si no, el motivo (queda en las notas del Director)."""
    if not final:
        return "sin final"
    if final.get("tipo") not in finales_permitidos(partida):
        return f"final «{final.get('tipo')}» no permitido ahora (fase {fase(partida)})"
    return None


# --- salud y muerte -----------------------------------------------------------------------------------------------

def tras_turno(partida: dict) -> str | None:
    """Después de cada turno del personaje: aplica el aviso de muerte. Devuelve "muerte" si acaba de morir (y se
    permite), "peligro" si acaba de entrar en peligro, o None."""
    e = partida["estado"]
    estaba = bool(e.get("en_peligro"))
    if e["salud"] <= 0:
        if estaba and muerte_posible(partida):
            e["muriendo"] = True
            return "muerte"
        e["salud"] = 1  # nunca de golpe: primero avisa
    if e["salud"] <= PELIGRO_SALUD:
        if estaba:
            e["peligro_turnos"] = e.get("peligro_turnos", 0) + 1
            return None
        e["en_peligro"], e["peligro_turnos"] = True, 0
        return "peligro"
    e.pop("en_peligro", None)
    e.pop("peligro_turnos", None)
    return None


def drenar(e: dict, mundo_seg: float):
    """Las heridas que empeoran quitan salud con el tiempo del mundo (sin bajar de 1: la muerte va por turnos)."""
    antes = e.get("heridas_al_seg")
    e["heridas_al_seg"] = mundo_seg
    if antes is None or mundo_seg <= antes:
        return
    n = sum(1 for h in e.get("heridas", []) if h.get("tendencia") == "empeora")
    if n:
        # La salud es entera: lo que no llega a un punto se acumula para la próxima vez
        e["drenaje"] = e.get("drenaje", 0) + (mundo_seg - antes) / 86400 * DRENAJE_DIA * n
        puntos = int(e["drenaje"])
        if puntos:
            e["drenaje"] -= puntos
            e["salud"] = max(1, e["salud"] - puntos)


def evolucionar_heridas(e: dict, cambios: list[dict]):
    """Lo que decide el Director: tendencia y efecto nuevo de cada herida (curada → se quita)."""
    for c in cambios:
        for h in list(e.get("heridas", [])):
            if h["tipo"] == c.get("tipo"):
                if c.get("tendencia") == "curada":
                    e["heridas"].remove(h)
                else:
                    h["tendencia"] = c.get("tendencia", h.get("tendencia", "estable"))
                    if c.get("efecto"):
                        h["efecto"] = c["efecto"]
                break


# --- tensión --------------------------------------------------------------------------------------------------------

def obligacion(partida: dict) -> str | None:
    """complicar | respiro | None, según la tensión de las últimas revisiones y los días sin eventos."""
    e = partida["estado"]
    t = e.get("tensiones", [])
    if e.get("final") or e.get("muriendo"):
        return None
    if len(t) >= REVISIONES_AGOBIO and all(x >= 4 for x in t[-REVISIONES_AGOBIO:]):
        return "respiro"
    if (len(t) >= REVISIONES_CALMA and all(x <= 1 for x in t[-REVISIONES_CALMA:])) \
            or e.get("dias_sin_evento", 0) >= DIAS_SIN_EVENTO:
        return "complicar"
    return None
