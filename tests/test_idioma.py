import random
from types import SimpleNamespace

from comun import idioma, personaje


def test_detectar():
    assert idioma.detectar("ok, I'm back. the water is gone and my leg is worse than it was") == "en"
    assert idioma.detectar("Hola. El modem funciona. No sé si me escuchan. Estoy en el océano") == "es"
    assert idioma.detectar("ok") is None  # demasiado corto para decidir
    assert not idioma.es_otro("Shukria. Battery is at 40 and the hull is leaking", "en")
    assert idioma.es_otro("La batería está al 60%. Si envío más mensajes se agota rápido.", "en")


class LLMIdiomas:
    """Contesta en español las primeras `malas` veces."""

    def __init__(self, malas):
        self.malas, self.llamadas = malas, []

    def __call__(self, mensajes, esquema, **kw):
        self.llamadas.append(mensajes)
        es = len(self.llamadas) <= self.malas
        txt = "no sé dónde estoy y la batería se acaba" if es else "i don't know where i am and the battery is dying"
        return SimpleNamespace(datos={"mensajes": [{"texto": txt, "retraso_seg": 0}], "siguiente_despertar": None})


def _partida():
    from tests.test_biblia import _semilla_brief
    from comun import biblia
    from tests.falso import LLMFalso
    s, b = _semilla_brief()
    return biblia.generar(LLMFalso(), s, b, revisar=False, primer_mensaje=False)


def test_repite_si_contesta_en_otro_idioma():
    p = _partida()
    llm = LLMIdiomas(malas=1)
    r = personaje.turno(llm, p, "They wrote:\nhola, ¿estás bien?")
    assert len(llm.llamadas) == 2 and r.otro_idioma == 1
    assert "English only" in llm.llamadas[1][-1]["content"]
    assert p["conversacion"][-1]["texto"].startswith("i don't know")


def test_no_insiste_para_siempre():
    p = _partida()
    llm = LLMIdiomas(malas=10)
    r = personaje.turno(llm, p, "x")
    assert len(llm.llamadas) == 1 + idioma.REINTENTOS and r.otro_idioma == idioma.REINTENTOS


def test_el_director_tambien_repite_si_escribe_en_otro_idioma():
    from comun import biblia, esquemas
    from tests.falso import ejemplo
    from tests.test_biblia import _semilla_brief
    llamadas = []

    def llm(mensajes, esquema, **kw):
        llamadas.append(kw.get("nombre"))
        d = ejemplo(esquema, kw.get("nombre", "x"))
        if kw.get("nombre") == "situacion" and llamadas.count("situacion") == 1:
            d["objetivo_tramo"] = "Llegar a un lugar seguro antes de que la lluvia suba y el teléfono pierda la conexión"
        return SimpleNamespace(datos=d)

    s, b = _semilla_brief()
    biblia.generar(llm, s, b, primer_mensaje=False)
    assert llamadas.count("situacion") == 2  # la primera salió en español


def test_limite_del_canal_en_el_esquema():
    from comun import esquemas
    sms = esquemas.respuesta_personaje([], [], 160)
    libre = esquemas.respuesta_personaje([], [], 0)
    assert sms["properties"]["mensajes"]["items"]["properties"]["texto"]["maxLength"] == 240
    assert libre["properties"]["mensajes"]["items"]["properties"]["texto"]["maxLength"] == 1800
