"""El modelo de texto por la entrada compartida de Llama-Swap, con turno de GPU Swap en cada llamada.

Desde el 2026-12-09 es Qwen4 35B A3B en Strata (antes Bonsai 2.5). Strata no tiene decodificación por gramática:
escribe el JSON a partir del esquema del prompt y lo valida al final (con jsonschema instalado en su Python); si no
cumple, responde 502 y aquí se repite la llamada, como cualquier error HTTP.

El Director piensa (modelo sin sufijo); el Personaje no (sufijo :nothink). La salida va siempre con un esquema JSON
(response_format), así que llega válida.
"""

from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from pc.gpuswap_cliente import Denegado, turno

log = logging.getLogger("anyone.llm")

URL = "http://127.0.0.1:8082/v1/chat/completions"
MODELO = "strata-qwen4-35b-a3b-shared"
# Si Llama-Swap está cerrado se arranca con su lanzador (como hacen Echo y Radio Slop).
ARRANQUE = Path(__file__).resolve().parents[3] / "Motores/Llama-Swap/Llama-Swap.vbs"  # en la carpeta de K-Lab

_arrancando = threading.Lock()


def _responde(url: str) -> bool:
    base = url.split("/v1/")[0]
    try:
        with urllib.request.urlopen(base + "/v1/models", timeout=3):
            return True
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return False


def asegurar_servidor(url: str = URL, espera: float = 60) -> None:
    """Llama-Swap responde, o se arranca (una sola vez aunque esperen varias llamadas). Si no hay lanzador o no
    arranca a tiempo, no hace nada más: la llamada fallará como antes y el VPS decide."""
    if _responde(url):
        return
    with _arrancando:
        if _responde(url):
            return
        if not ARRANQUE.exists():
            log.warning("Llama-Swap no responde y no está su lanzador (%s)", ARRANQUE)
            return
        log.info("Llama-Swap no responde: lo arranco (%s)", ARRANQUE)
        subprocess.Popen(["wscript.exe", str(ARRANQUE)], cwd=str(ARRANQUE.parent))
        fin = time.monotonic() + espera
        while time.monotonic() < fin:
            time.sleep(1)
            if _responde(url):
                log.info("Llama-Swap en marcha")
                return
        log.warning("Llama-Swap no arrancó en %.0f s", espera)


def recurso(modelo: str) -> str:
    """Cómo llama GPU Swap al modelo: «qwen4» para la entrada de Strata, «bonsai» para las demás."""
    return "qwen4" if "qwen4" in modelo.lower() else "bonsai"


TOPES = ("maxLength", "maxItems")


def sin_topes(esquema):
    """El esquema sin maxLength ni maxItems (se aplican luego con ajustar); el resto se queda para que Strata valide."""
    if isinstance(esquema, dict):
        # Un tope es una clave con un número; un campo que se llamara así tendría un esquema (dict), no un número.
        return {k: sin_topes(v) for k, v in esquema.items() if not (k in TOPES and isinstance(v, int))}
    if isinstance(esquema, list):
        return [sin_topes(x) for x in esquema]
    return esquema


def recortar(texto: str, maximo: int) -> str:
    """Corta en el último final de frase que quepa (al menos a media longitud); si no hay, en el último espacio."""
    if len(texto) <= maximo:
        return texto
    trozo = texto[:maximo]
    fin = max(trozo.rfind(s) for s in (". ", "! ", "? ", ".\n", "!\n", "?\n", '." ', '!" ', '?" '))
    if trozo.endswith((".", "!", "?")):
        fin = max(fin, len(trozo) - 1)
    if fin >= maximo // 2:
        return trozo[:fin + 1].rstrip()
    espacio = trozo.rfind(" ")
    return (trozo[:espacio] if espacio >= maximo // 2 else trozo).rstrip(" ,;:")


def ajustar(datos, esquema):
    """Aplica a la respuesta los maxLength y maxItems del esquema (también dentro de objetos, listas y anyOf)."""
    if not isinstance(esquema, dict):
        return datos
    for rama in esquema.get("anyOf", []) + esquema.get("oneOf", []):
        if isinstance(rama, dict) and _encaja(datos, rama):
            return ajustar(datos, rama)
    if isinstance(datos, str) and isinstance(esquema.get("maxLength"), int):
        return recortar(datos, esquema["maxLength"])
    if isinstance(datos, list):
        if isinstance(esquema.get("maxItems"), int):
            datos = datos[:esquema["maxItems"]]
        return [ajustar(x, esquema.get("items", {})) for x in datos]
    if isinstance(datos, dict):
        props = esquema.get("properties", {})
        return {k: ajustar(v, props.get(k, {})) for k, v in datos.items()}
    return datos


def _encaja(valor, rama: dict) -> bool:
    tipo = rama.get("type")
    tipos = {"string": str, "array": list, "object": dict, "integer": int, "number": (int, float), "boolean": bool,
             "null": type(None)}
    if isinstance(tipo, list):
        return any(isinstance(valor, tipos.get(t, object)) for t in tipo)
    return isinstance(valor, tipos.get(tipo, object)) if tipo else False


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


class LLM:
    def __init__(self, cliente: str = "anyone", prioridad: str = "fondo", *, url: str = URL, modelo: str = MODELO,
                 timeout: float = 600, registro: bool = True, insistir: bool = True, espera_max: float | None = None):
        """insistir: si GPU Swap deniega (juego, pausa) o corta, esperar y volver a intentarlo; si no, lanzar
        Denegado/Cortado (el worker se lo dice al VPS, que decide). espera_max: lo más que se espera en la cola."""
        self.cliente, self.prioridad, self.url, self.modelo, self.timeout = cliente, prioridad, url, modelo, timeout
        self.insistir, self.espera_max = insistir, espera_max
        self.registro: list[Resultado] | None = [] if registro else None

    def __call__(self, mensajes: list[dict], esquema: dict, *, pensar: bool, nombre: str = "respuesta",
                 max_tokens: int = 6000, temperatura: float | None = None) -> Resultado:
        # Strata valida el esquema al final y rechaza entera una respuesta con un texto un poco largo (minutos perdidos
        # en el Director): los topes de longitud y de elementos se aplican aquí después, como cortaba la gramática.
        sin_gramatica = recurso(self.modelo) == "qwen4"
        cuerpo = {
            "model": self.modelo if pensar else self.modelo + ":nothink",
            "messages": mensajes,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": nombre, "schema": sin_topes(esquema) if sin_gramatica else esquema}},
            "max_tokens": max_tokens,
        }
        if temperatura is not None:
            cuerpo["temperature"] = temperatura
        esperas = []
        asegurar_servidor(self.url)  # antes del turno: arrancar Llama-Swap no ocupa la GPU
        while True:
            try:
                with turno(self.cliente, [recurso(self.modelo)], prioridad=self.prioridad, segundos=60 if pensar else 15,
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
        if sin_gramatica:
            r.datos = ajustar(r.datos, esquema)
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
            except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                if isinstance(e, urllib.error.HTTPError):  # el motivo va en el cuerpo (Strata: structured_output_failed)
                    motivo = e.read().decode(errors="replace")[:500]
                    log.warning("HTTP %s (intento %d): %s", e.code, intento + 1, motivo)
                    e.msg = f"{e.msg}: {motivo}"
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
