"""Bonsai por la entrada compartida de Llama-Swap, con turno de GPU Swap en cada llamada.

El Director piensa (modelo sin sufijo); el Personaje no (sufijo :nothink). La salida va siempre con un esquema JSON
(response_format), así que llega válida.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from pc.gpuswap_cliente import Denegado, turno

URL = "http://127.0.0.1:8082/v1/chat/completions"
MODELO = "llama-bonsai2.5-27b-ptq1-shared"


class Cortado(Exception):
    """GPU Swap pidió la GPU a mitad de una llamada."""


@dataclass
class Resultado:
    datos: dict
    texto: str
    razonamiento: str
    segundos: float
    tokens_entrada: int
    tokens_salida: int
    fin: str
    nombre: str = ""
    esperas: list = field(default_factory=list)  # cortes o turnos denegados antes de conseguirlo


class Bonsai:
    def __init__(self, cliente: str = "anyone", prioridad: str = "fondo", *, url: str = URL, modelo: str = MODELO,
                 timeout: float = 600, registro: bool = True, insistir: bool = True, espera_max: float | None = None):
        """insistir: si GPU Swap deniega (juego, pausa) o corta, esperar y volver a intentarlo; si no, lanzar
        Denegado/Cortado (el worker se lo dice al VPS, que decide). espera_max: lo más que se espera en la cola."""
        self.cliente, self.prioridad, self.url, self.modelo, self.timeout = cliente, prioridad, url, modelo, timeout
        self.insistir, self.espera_max = insistir, espera_max
        self.registro: list[Resultado] | None = [] if registro else None

    def __call__(self, mensajes: list[dict], esquema: dict, *, pensar: bool, nombre: str = "respuesta",
                 max_tokens: int = 6000, temperatura: float | None = None) -> Resultado:
        cuerpo = {
            "model": self.modelo if pensar else self.modelo + ":nothink",
            "messages": mensajes,
            "response_format": {"type": "json_schema", "json_schema": {"name": nombre, "schema": esquema}},
            "max_tokens": max_tokens,
        }
        if temperatura is not None:
            cuerpo["temperature"] = temperatura
        esperas = []
        while True:
            try:
                with turno(self.cliente, ["bonsai"], prioridad=self.prioridad, segundos=60 if pensar else 15,
                           espera_max=self.espera_max) as t:
                    r = self._llamar_vigilando(cuerpo, t)
                break
            except Cortado:
                if not self.insistir:
                    raise
                esperas.append(("cortado", time.time()))
            except Denegado as e:  # fondo espera sola; esto es pausa/juego con espera_max o similar
                if not self.insistir:
                    raise
                esperas.append((e.motivo, time.time()))
                time.sleep(30)
        r.nombre, r.esperas = nombre, esperas
        if self.registro is not None:
            self.registro.append(r)
        return r

    def _llamar_vigilando(self, cuerpo: dict, t) -> Resultado:
        """La petición va en un hilo; si GPU Swap corta el turno, se abandona (Llama-Swap se descarga igual)."""
        salida: dict = {}

        def hacer():
            try:
                salida["r"] = self._llamar(cuerpo)
            except BaseException as e:  # noqa: BLE001 — se relanza en el hilo principal
                salida["e"] = e

        h = threading.Thread(target=hacer, daemon=True)
        h.start()
        while h.is_alive():
            h.join(0.5)
            if t.cancelado():
                raise Cortado(t.motivo)
        if "e" in salida:
            raise salida["e"]
        return salida["r"]

    def _llamar(self, cuerpo: dict) -> Resultado:
        req = urllib.request.Request(self.url, json.dumps(cuerpo).encode(), headers={"Content-Type": "application/json"})
        t0 = time.monotonic()
        for intento in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    d = json.load(resp)
                break
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                if intento == 2:
                    raise
                time.sleep(5)
        segundos = time.monotonic() - t0
        eleccion = d["choices"][0]
        msg = eleccion["message"]
        texto = msg.get("content") or ""
        uso = d.get("usage", {})
        try:
            datos = json.loads(texto)
        except ValueError:
            datos = {}  # solo si se cortó por longitud
        return Resultado(datos=datos, texto=texto, razonamiento=msg.get("reasoning_content") or "", segundos=segundos,
                         tokens_entrada=uso.get("prompt_tokens", 0), tokens_salida=uso.get("completion_tokens", 0),
                         fin=eleccion.get("finish_reason", ""))
