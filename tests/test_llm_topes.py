"""Con Strata (sin gramática) los topes de longitud y de elementos se quitan del esquema y se aplican después."""
from comun.esquemas import entero, lista, o_nulo, obj, texto
from pc.llm import ajustar, recortar, recurso, sin_topes

ESQ = obj({
    "titulo": texto(5, 40),
    "notas": lista(texto(5, 30), 1, 2),
    "extra": o_nulo(texto(5, 20)),
    "n": entero(0, 9),
})


def test_recurso_por_modelo():
    assert recurso("strata-qwen4-35b-a3b-shared") == "qwen4"
    assert recurso("llama-bonsai2.5-27b-ptq1-shared") == "bonsai"


def test_sin_topes_quita_solo_los_maximos():
    s = str(sin_topes(ESQ))
    assert "maxLength" not in s and "maxItems" not in s
    assert "minLength" in s and "minItems" in s and "required" in s


def test_recortar_en_final_de_frase():
    t = "Primera frase entera. Segunda frase que no cabe en el tope."
    assert recortar(t, 30) == "Primera frase entera."
    assert recortar("corto", 30) == "corto"
    assert len(recortar("palabras sin ningun punto que se alargan mucho", 20)) <= 20


def test_ajustar_textos_listas_y_nulos():
    d = ajustar({"titulo": "Un título larguísimo. Que sigue y sigue sin parar nunca.", "notas": ["a" * 10, "b" * 10, "c" * 10],
                 "extra": None, "n": 3}, ESQ)
    assert d["titulo"] == "Un título larguísimo."
    assert d["notas"] == ["a" * 10, "b" * 10]
    assert d["extra"] is None and d["n"] == 3
    assert ajustar({"extra": "x" * 25 + ". y"}, ESQ)["extra"] == "x" * 20
