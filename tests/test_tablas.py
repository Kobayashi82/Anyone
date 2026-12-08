import random

from comun import tablas


def test_semilla_reproducible():
    t = tablas.cargar()
    assert tablas.semilla(random.Random(7), t) == tablas.semilla(random.Random(7), t)


def test_canal_compatible_con_lugar():
    t = tablas.cargar()
    zonas_lugar = {f["texto"]: set(f["zonas"]) for f in t["lugares"]}
    zonas_canal = {f["texto"]: set(f["zonas"]) for f in t["canales"]}
    for i in range(300):
        s = tablas.semilla(random.Random(i), t)
        assert zonas_lugar[s.lugar] & zonas_canal[s.canal], (s.lugar, s.canal)


def test_todo_lugar_tiene_canal():
    t = tablas.cargar()
    for lugar in t["lugares"]:
        assert any(set(lugar["zonas"]) & set(c["zonas"]) for c in t["canales"]), lugar["texto"]


def test_brief_y_edad():
    t = tablas.cargar()
    for i in range(100):
        rng = random.Random(i)
        s = tablas.semilla(rng, t)
        b = tablas.brief_al_azar(rng, t)
        assert 16 <= s.edad <= 79
        assert b.duracion_min_dias < b.duracion_max_dias
