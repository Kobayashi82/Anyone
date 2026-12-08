"""Tablas de azar: el código elige la combinación de partida para que las historias no se parezcan."""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass

from comun.prompts import ruta


def cargar(idioma: str = "en") -> dict:
    return json.loads(ruta(idioma, "tablas.json").read_text(encoding="utf-8"))


def _elegir(rng: random.Random, filas: list[dict]) -> dict:
    return rng.choices(filas, weights=[f.get("peso", 1) for f in filas])[0]


@dataclass
class Semilla:
    lugar: str
    causa: str
    realismo: str
    oficio: str
    edad: int
    origen: str
    rasgo: str
    defecto: str
    complicacion: str
    canal: str
    papel_jugador: str

    def a_dict(self) -> dict:
        return asdict(self)


@dataclass
class Brief:
    texto: str = ""
    tono: str = "balanced"
    puede_morir: bool = True
    duracion_min_dias: int = 5
    duracion_max_dias: int = 14

    def a_dict(self) -> dict:
        return asdict(self)


def semilla(rng: random.Random, tablas: dict) -> Semilla:
    lugar = _elegir(rng, tablas["lugares"])
    zonas = set(lugar["zonas"])
    canales = [c for c in tablas["canales"] if zonas & set(c["zonas"])]
    lo, hi = (int(x) for x in _elegir(rng, tablas["edades"])["texto"].split("-"))
    return Semilla(
        lugar=lugar["texto"],
        causa=_elegir(rng, tablas["causas"])["texto"],
        realismo=_elegir(rng, tablas["realismo"])["texto"],
        oficio=_elegir(rng, tablas["oficios"])["texto"],
        edad=rng.randint(lo, hi),
        origen=_elegir(rng, tablas["origenes"])["texto"],
        rasgo=_elegir(rng, tablas["rasgos"])["texto"],
        defecto=_elegir(rng, tablas["defectos"])["texto"],
        complicacion=_elegir(rng, tablas["complicaciones"])["texto"],
        canal=_elegir(rng, canales)["texto"],
        papel_jugador=_elegir(rng, tablas["papeles_jugador"])["texto"],
    )


def brief_al_azar(rng: random.Random, tablas: dict) -> Brief:
    """Para las pruebas: un brief como los que pondría un jugador (a menudo vacío: «sorpréndeme»)."""
    minimo = rng.choice([3, 5, 7])
    return Brief(
        texto=_elegir(rng, tablas["briefs"])["texto"],
        tono=_elegir(rng, tablas["tonos"])["texto"],
        puede_morir=rng.random() < 0.75,
        duracion_min_dias=minimo,
        duracion_max_dias=minimo + rng.choice([5, 7, 10]),
    )
