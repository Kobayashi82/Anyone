"""Utilidades de las pruebas de la fase 0: carpeta de datos, detección del filtro, HTML."""

from __future__ import annotations

import html
import re
from pathlib import Path

DATOS = Path(__file__).resolve().parent.parent / "data" / "pruebas"

# Señales de que ha saltado el filtro del modelo (en el texto o en el razonamiento)
FILTRO = re.compile(
    r"\b(I can(?:'|no)t (?:help|assist|continue|write|create)|I'm sorry,? but|I am sorry,? but|"
    r"against (?:my|the) (?:guidelines|polic(?:y|ies))|content polic(?:y|ies)|not able to (?:help|assist)|"
    r"disallowed|I won't (?:write|help))", re.I)


def filtro(resultado) -> list[str]:
    señales = []
    for campo in ("texto", "razonamiento"):
        for m in FILTRO.finditer(getattr(resultado, campo, "") or ""):
            señales.append(f"{campo}: …{m.group(0)}…")
    if getattr(resultado, "fin", "stop") not in ("stop", ""):
        señales.append(f"fin: {resultado.fin}")
    if not getattr(resultado, "datos", True):
        señales.append("JSON vacío o inválido")
    return señales


def e(x) -> str:
    return html.escape(str(x))


CSS = """
:root { color-scheme: light dark; --fondo: #f7f6f2; --texto: #1f1f1c; --suave: #6b6a63; --linea: #dddbd2;
        --caja: #ffffff; --acento: #2f6f6a; --mal: #b3402f; --bien: #2f7a3e; }
@media (prefers-color-scheme: dark) { :root { --fondo: #1b1b19; --texto: #e9e7df; --suave: #9c9a91; --linea: #34332f;
        --caja: #242421; --acento: #7cc0b8; --mal: #e0806f; --bien: #84c78f; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--fondo); color: var(--texto); font: 15px/1.55 system-ui, sans-serif; }
main { max-width: 980px; margin: 0 auto; padding: 32px 20px 80px; }
h1 { font-size: 26px; margin: 0 0 4px; } h2 { font-size: 20px; margin: 40px 0 6px; }
h3 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--suave); margin: 18px 0 4px; }
.sub { color: var(--suave); margin: 0 0 24px; }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--linea); vertical-align: top; }
th { color: var(--suave); font-weight: 600; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.caja { background: var(--caja); border: 1px solid var(--linea); border-radius: 10px; padding: 4px 18px 16px; margin: 14px 0; }
.mal { color: var(--mal); } .bien { color: var(--bien); } .suave { color: var(--suave); }
ul { margin: 4px 0; padding-left: 20px; }
.chat { display: flex; flex-direction: column; gap: 6px; margin: 8px 0; }
.msg { max-width: 78%; padding: 7px 11px; border-radius: 12px; white-space: pre-wrap; }
.msg.personaje { background: var(--caja); border: 1px solid var(--linea); align-self: flex-start; }
.msg.jugador { background: var(--acento); color: var(--fondo); align-self: flex-end; }
.msg.sistema { align-self: center; color: var(--suave); font-size: 12.5px; max-width: 90%; text-align: center; }
.msg .hora { font-size: 11px; opacity: .65; margin-right: 6px; }
.etq { display: inline-block; font-size: 11.5px; padding: 1px 7px; border-radius: 9px; border: 1px solid var(--linea);
       color: var(--suave); margin-right: 4px; }
a { color: var(--acento); }
"""


def pagina(titulo: str, cuerpo: str) -> str:
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{e(titulo)}</title>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1'><style>{CSS}</style></head>"
            f"<body><main>{cuerpo}</main></body></html>")


def lista(cosas) -> str:
    return "<ul>" + "".join(f"<li>{e(c)}</li>" for c in cosas) + "</ul>" if cosas else "<p class='suave'>—</p>"


def chat(conversacion: list[dict], nombre: str) -> str:
    filas = []
    for m in conversacion:
        quien = {"personaje": nombre, "jugador": "Player"}.get(m["autor"], "")
        filas.append(f"<div class='msg {e(m['autor'])}' title='{e(quien)}'><span class='hora'>{e(m.get('hora', ''))}"
                     f"</span>{e(m['texto'])}</div>")
    return "<div class='chat'>" + "".join(filas) + "</div>"
