"""La página de la prueba a ciegas del español (data/espanol.json → data/espanol/index.html).

Cada momento de la partida con las dos versiones (A y B al azar). Los votos se guardan en la base de datos de la página
(colección «votos», un documento por momento) para leerlos luego desde aquí; sin ella, en el navegador.

    uv run python -m pruebas.espanol_pagina
"""

from __future__ import annotations

import json
import re

from pruebas.comun import DATOS

LINEA = re.compile(r"^\[(\d\d:\d\d)\] ([^:]+): (.*)$")


def momentos() -> list[dict]:
    todo = json.loads((DATOS / "espanol.json").read_text(encoding="utf-8"))
    salida = []
    for i, p in enumerate(todo["partidas"]):
        nombre = p["nombre"].split()[0]
        for j, t in enumerate(p["turnos"]):
            lineas = []
            for x in t["contexto"].splitlines():
                m = LINEA.match(x.strip())
                if m:
                    lineas.append({"h": m[1], "yo": m[2] != nombre, "t": m[3]})
            salida.append({"id": f"p{i + 1}t{j + 1}", "partida": p["titulo"], "nombre": p["nombre"],
                           "premisa": p["premisa"], "antes": lineas[-4:], "suceso": t["suceso"],
                           "a": t["a"], "b": t["b"], "directo": t["directo"], "en": t["en"]})
    return salida


PLANTILLA = (DATOS.parent.parent / "pruebas" / "espanol_pagina.html").read_text(encoding="utf-8") \
    if (DATOS.parent.parent / "pruebas" / "espanol_pagina.html").exists() else None


def main():
    datos = json.dumps(momentos(), ensure_ascii=False).replace("<", "\\u003c")
    html = PLANTILLA.replace("/*DATOS*/[]", datos)
    destino = DATOS / "espanol"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "index.html").write_text(html, encoding="utf-8")
    print(destino / "index.html")


if __name__ == "__main__":
    main()
