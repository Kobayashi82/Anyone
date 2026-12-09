"""Cliente del worker del PC: se usa como el `llm` de comun/ (mismo contrato que pc.llm.LLM)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from types import SimpleNamespace


class NoDisponible(Exception):
    """El PC no contesta (apagado, sin túnel) o no da turno (juego, GPU ocupada). motivo: apagado|ocupado|error."""

    def __init__(self, motivo: str, detalle: str = ""):
        super().__init__(f"{motivo}: {detalle}" if detalle else motivo)
        self.motivo, self.detalle = motivo, detalle


class Worker:
    def __init__(self, url: str, clave: str, prioridad: str = "fondo", timeout: float = 1800):
        self.url, self.clave, self.prioridad, self.timeout = url.rstrip("/"), clave.strip(), prioridad, timeout
        self.registro: list = []

    def _pedir(self, metodo: str, ruta: str, datos: dict | None = None, timeout: float | None = None) -> dict:
        cuerpo = json.dumps(datos).encode() if datos is not None else None
        req = urllib.request.Request(self.url + ruta, cuerpo, method=metodo, headers={
            "Authorization": f"Bearer {self.clave}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                d = json.load(e)
            except ValueError:
                d = {}
            if e.code == 503:
                raise NoDisponible("ocupado", d.get("ocupado", "")) from None
            raise NoDisponible("error", d.get("error", f"HTTP {e.code}")) from None
        except (urllib.error.URLError, OSError) as e:
            raise NoDisponible("apagado", str(e)) from None

    def __call__(self, mensajes: list[dict], esquema: dict, *, pensar: bool, nombre: str = "respuesta",
                 max_tokens: int = 6000, **_):
        d = self._pedir("POST", "/generar", {"mensajes": mensajes, "esquema": esquema, "pensar": pensar,
                                              "nombre": nombre, "max_tokens": max_tokens, "prioridad": self.prioridad})
        r = SimpleNamespace(datos=d.get("datos") or {}, segundos=d.get("segundos", 0), nombre=nombre,
                            tokens_entrada=d.get("tokens_entrada", 0), tokens_salida=d.get("tokens_salida", 0),
                            fin=d.get("fin", ""), texto="", razonamiento="")
        self.registro.append(r)
        return r

    def estado(self) -> dict:
        return self._pedir("GET", "/estado", timeout=5)

    def traducir(self, textos: list[str], contexto: list[str], quien: str = "") -> list[str]:
        """Los mensajes del personaje al español (Hy-MT2 en CPU, en el PC). Lanza NoDisponible si no se puede."""
        d = self._pedir("POST", "/traducir", {"textos": textos, "contexto": contexto, "quien": quien}, timeout=600)
        tr = d.get("traducciones")
        if not isinstance(tr, list) or len(tr) != len(textos):
            raise NoDisponible("error", "traducción incompleta")
        return tr

    def soltar(self) -> dict:
        """No hay nada que generar en un rato: el PC suelta el modelo (si nadie más lo usa)."""
        return self._pedir("POST", "/soltar", {}, timeout=20)
