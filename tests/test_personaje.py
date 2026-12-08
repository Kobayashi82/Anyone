from comun import personaje


def _partida():
    return {
        "biblia": {},
        "estado": {"hora_mundo": "23:50", "dia_partida": 1, "ubicacion": "hut", "en_comunicador": True,
                   "actividad": "waiting", "salud": 80, "heridas": [],
                   "recursos": {"water": {"cantidad": 1.5, "unidad": "liters"}}, "inventario": ["knife", "3 matches"]},
        "memoria": {"hechos": ["the cave is east"]},
        "conversacion": [],
    }


def test_aplicar_cambios():
    p = _partida()
    avisos = personaje.aplicar(p, {
        "mensajes": [{"texto": "ok", "retraso_seg": 0}, {"texto": "going", "retraso_seg": 120}],
        "cambios_estado": {"ubicacion": "beach", "salud_cambio": -30,
                           "recursos_cambio": [{"nombre": "Water", "cambio": -2}, {"nombre": "rope", "cambio": 1}],
                           "recursos_nuevos": [{"nombre": "wood", "cantidad": 3, "unidad": "logs"}],
                           "inventario_menos": ["matches", "rope"], "inventario_mas": ["stick"]},
        "hechos_nuevos": ["boot prints on the sand", "the cave is east"],
        "siguiente_despertar": {"en_minutos": 60, "motivo": "wood", "mensaje_respaldo": "back"},
    })
    e = p["estado"]
    assert e["ubicacion"] == "beach" and e["salud"] == 50
    assert e["recursos"]["water"]["cantidad"] == 0 and e["recursos"]["wood"]["cantidad"] == 3
    assert e["inventario"] == ["knife", "stick"]
    assert any("water" in a for a in avisos) and any("rope" in a for a in avisos)
    assert e["minutos_en_comunicador"] == 0
    assert p["memoria"]["hechos"] == ["the cave is east", "boot prints on the sand"]
    assert e["en_comunicador"] is False
    assert [m["hora"] for m in p["conversacion"]] == ["23:50", "23:52"]
    assert e["hora_mundo"] == "23:52"


def test_avanzar_cambia_de_dia():
    p = _partida()
    personaje.avanzar(p, 30)
    assert p["estado"]["hora_mundo"] == "00:20" and p["estado"]["dia_partida"] == 2


def test_nombres_con_guiones_bajos():
    p = _partida()
    p["estado"]["recursos"] = {"phone battery": {"cantidad": 50, "unidad": "%"}}
    assert personaje.aplicar(p, {"cambios_estado": {"recursos_cambio": [{"nombre": "phone_battery", "cambio": -5}]},
                                 "siguiente_despertar": None}) == []
    assert p["estado"]["recursos"]["phone battery"]["cantidad"] == 45


def test_esquema_con_nombres_exactos():
    from comun import esquemas
    esq = esquemas.respuesta_personaje(["water"], ["knife"])
    cambios = esq["properties"]["cambios_estado"]["properties"]
    assert cambios["recursos_cambio"]["items"]["properties"]["nombre"]["enum"] == ["water"]
    assert cambios["inventario_menos"]["items"]["enum"] == ["knife"]


def test_minutos_en_comunicador():
    p = _partida()
    personaje.avanzar(p, 5)
    personaje.avanzar(p, 7)
    assert p["estado"]["minutos_en_comunicador"] == 12


def test_sin_repetir_frases():
    from comun.personaje import sin_repetir
    antes = ["I am back at the ledge. The battery is at 31%. Do not send long messages."]
    d = {"mensajes": [{"texto": "I'm back at the ledge. The battery is at 31%.", "retraso_seg": 0},
                      {"texto": "Ok. Something splashed in the lower cave.", "retraso_seg": 4}]}
    assert sin_repetir(d, antes) == 2
    assert [m["texto"] for m in d["mensajes"]] == ["Ok. Something splashed in the lower cave."]


def test_si_todo_es_repetido_lo_intenta_otra_vez():
    from types import SimpleNamespace
    from comun import personaje
    from tests.falso import LLMFalso
    partida = _partida_minima()
    partida["conversacion"] = [{"autor": "personaje", "texto": "The water is rising fast below me.", "hora": "10:00"}]
    repetido = {"mensajes": [{"texto": "The water is rising fast below me.", "retraso_seg": 0}],
                "siguiente_despertar": None}
    nuevo = {"mensajes": [{"texto": "a rope! there's a rope on the ledge", "retraso_seg": 0}],
             "siguiente_despertar": None}
    llm = LLMFalso({"personaje": [repetido, nuevo]})
    r = personaje.turno(llm, partida, "Nobody wrote.", "en")
    assert len(llm.llamadas) == 2 and "repeats what you already told them" in llm.llamadas[1].mensajes[-1]["content"]
    assert r.datos["mensajes"][0]["texto"].startswith("a rope")


def _partida_minima():
    import random
    from comun import biblia, tablas
    from tests.falso import LLMFalso
    t = tablas.cargar("en")
    return biblia.generar(LLMFalso(), tablas.semilla(random.Random(1), t), tablas.Brief(), "en",
                          revisar=False, primer_mensaje=False)
