import random
from collections import Counter

from comun import dados


def test_riesgo_alto_falla_mas():
    rng = random.Random(3)
    bajo = Counter(dados.tirar("bajo", rng) for _ in range(2000))
    alto = Counter(dados.tirar("alto", rng) for _ in range(2000))
    assert alto["fallo"] > 3 * bajo["fallo"]
    assert bajo["exito"] > alto["exito"]
