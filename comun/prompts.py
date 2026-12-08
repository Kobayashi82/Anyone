"""Paquetes de prompts por idioma (prompts/<idioma>/). Las plantillas usan $variables (string.Template)."""

from __future__ import annotations

from pathlib import Path
from string import Template

RAIZ = Path(__file__).resolve().parent.parent / "prompts"


def ruta(idioma: str, nombre: str) -> Path:
    return RAIZ / idioma / nombre


def cargar(idioma: str, plantilla: str) -> str:
    return ruta(idioma, plantilla + ".md").read_text(encoding="utf-8").strip()


def rellenar(idioma: str, plantilla: str, **valores) -> str:
    """Rellena la plantilla; si falta una variable, falla (mejor que mandar un prompt a medias)."""
    return Template(cargar(idioma, plantilla)).substitute(**valores)


def textos(idioma: str) -> dict:
    """Textos cortos que maneja la IA (sucesos, etiquetas), en prompts/<idioma>/textos.json."""
    import json
    return json.loads(ruta(idioma, "textos.json").read_text(encoding="utf-8"))


def t(plantilla: str, **valores) -> str:
    return Template(plantilla).substitute(**valores)
