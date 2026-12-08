"""Los dados los tira el código: la IA declara la acción y su riesgo, nunca el resultado."""

from __future__ import annotations

import random

# (éxito, parcial, fallo)
PROBABILIDADES = {
    "bajo": (0.80, 0.15, 0.05),
    "medio": (0.55, 0.30, 0.15),
    "alto": (0.30, 0.35, 0.35),
}
RESULTADOS = ("exito", "parcial", "fallo")


def tirar(riesgo: str, rng: random.Random | None = None) -> str:
    rng = rng or random.Random()
    return rng.choices(RESULTADOS, weights=PROBABILIDADES[riesgo])[0]
