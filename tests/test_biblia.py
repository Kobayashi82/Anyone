import random

from comun import biblia, esquemas, tablas
from tests.falso import LLMFalso


def _semilla_brief(puede_morir=True):
    t = tablas.cargar()
    s = tablas.semilla(random.Random(1), t)
    return s, tablas.Brief(texto="something at sea", puede_morir=puede_morir)


def test_generar_por_pasos():
    llm = LLMFalso()
    s, b = _semilla_brief()
    p = biblia.generar(llm, s, b)
    nombres = [c.nombre for c in llm.llamadas]
    assert nombres == esquemas.PASOS + ["revision", "personaje"]
    pensando = {c.nombre for c in llm.llamadas if c.pensar}
    assert pensando == {"revision"}  # los pasos y el Personaje, sin razonamiento
    assert p["biblia"]["secretos"][0]["id"] == "s1"
    assert p["memoria"]["hilos_abiertos"][0]["id"] == "h1"
    assert p["estado"]["en_comunicador"] is True  # el primer mensaje no se va
    assert p["conversacion"] and p["conversacion"][0]["autor"] == "personaje"
    # el brief y la semilla llegan al prompt; los secretos nunca al Personaje
    assert "something at sea" in llm.llamadas[0].mensajes[1]["content"]
    assert s.lugar in llm.llamadas[0].mensajes[1]["content"]
    texto_personaje = " ".join(m["content"] for m in llm.llamadas[-1].mensajes)
    assert p["biblia"]["secretos"][0]["vago"] not in texto_personaje.replace(p["biblia"]["personaje"]["nombre"], "")


def test_revision_rehace_pasos():
    rev_mal = {"comprobaciones": {}, "pasos_a_rehacer": ["situacion", "canal"], "instrucciones": "more battery limits"}
    llm = LLMFalso({"revision": [rev_mal]})
    s, b = _semilla_brief()
    p = biblia.generar(llm, s, b, primer_mensaje=False)
    nombres = [c.nombre for c in llm.llamadas]
    assert nombres == esquemas.PASOS + ["revision", "canal", "situacion", "revision"]
    assert p["rehechos"] == ["canal", "situacion"]
    assert "more battery limits" in llm.llamadas[6]["mensajes"][1]["content"] if isinstance(llm.llamadas[6], dict) \
        else "more battery limits" in llm.llamadas[6].mensajes[1]["content"]
    assert len(p["revisiones"]) == 2


def test_sin_muerte_si_no_puede_morir():
    def mundo(esq):
        from tests.falso import ejemplo
        d = ejemplo(esq, "mundo")
        d["tipos_final"] = ["rescate", "muerte"]
        return d
    llm = LLMFalso({"mundo": mundo})
    s, b = _semilla_brief(puede_morir=False)
    p = biblia.generar(llm, s, b, revisar=False, primer_mensaje=False)
    assert p["biblia"]["tipos_final"] == ["rescate"]
