"""Traductor de las partidas en español: Hy-MT2 30B-A3B en CPU (fase 9 de Anyone.md).

La historia va entera en inglés por dentro; solo se traduce lo que lee el jugador (los mensajes del personaje). Se
arranca un llama-server en CPU cuando hace falta (carga en unos segundos, ~18 GB de RAM, 0 de VRAM: no pasa por GPU
Swap) y se cierra tras APAGAR_S sin uso.

Cómo se traduce (decidido el 8-dic con 63 mensajes reales y confirmado el 9-dic a ciegas contra Qwen4 escribiendo
directamente en español, 15 a 6): la plantilla oficial con contexto («Background Information»), en el fondo los
últimos mensajes de la conversación y el tuteo; temperatura 0; un mensaje por llamada; si el original va en
minúsculas, la traducción también.
"""

from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

KLAB = Path(__file__).resolve().parents[3]  # Anyone está en Texto\Anyone
SERVIDOR = KLAB / "Motores/Llama-CPP/llama-server.exe"
MODELO = KLAB / "Modelos/Texto/Traductores/Hy-MT2-30B-A3B-Q4_K_M.gguf"
PUERTO = 8098
APAGAR_S = 10 * 60
CONTEXTO = 6  # líneas de la conversación en el fondo

# La plantilla oficial de Hy-MT2 con contexto, tal cual
HYMT = ("[Background Information]\n{fondo}\n\nPlease translate the following text into Spanish, taking the provided "
        "background information into consideration.\n\n[Source Text]\n{texto}")
# Sin la indicación de tuteo trata al jugador de usted o de ustedes
FONDO = ("Text messages in a survival story between two strangers. In Spanish they address each other informally "
         "(tú, never usted or ustedes). Recent conversation:\n{contexto}")

log = logging.getLogger("traductor")


class Traductor:
    def __init__(self, servidor: Path = SERVIDOR, modelo: Path = MODELO, puerto: int = PUERTO,
                 apagar_s: float = APAGAR_S):
        self.servidor, self.modelo, self.puerto, self.apagar_s = servidor, modelo, puerto, apagar_s
        self.proceso: subprocess.Popen | None = None
        self.ultimo = 0.0
        self.cerrojo = threading.Lock()
        threading.Thread(target=self._vigilar, daemon=True, name="traductor").start()

    # --- el servidor ------------------------------------------------------------------------------------------------

    def _vivo(self) -> bool:
        return self.proceso is not None and self.proceso.poll() is None

    def _arrancar(self):
        if self._vivo():
            return
        t0 = time.monotonic()
        self.proceso = subprocess.Popen(
            [str(self.servidor), "-m", str(self.modelo), "--host", "127.0.0.1", "--port", str(self.puerto),
             "-c", "8192", "-ngl", "0", "--jinja", "-t", "8"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.puerto}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            if self.proceso.poll() is not None:
                raise RuntimeError("el traductor (llama-server) se ha cerrado al arrancar")
            if time.monotonic() - t0 > 180:
                self._parar()
                raise RuntimeError("el traductor no ha arrancado en 3 min")
            time.sleep(0.5)
        log.info("traductor cargado en %.1f s", time.monotonic() - t0)

    def _parar(self):
        if self.proceso is not None:
            self.proceso.terminate()
            try:
                self.proceso.wait(20)
            except subprocess.TimeoutExpired:
                self.proceso.kill()
            self.proceso = None

    def _vigilar(self):
        while True:
            time.sleep(30)
            with self.cerrojo:
                if self._vivo() and time.monotonic() - self.ultimo > self.apagar_s:
                    self._parar()
                    log.info("traductor descargado (%d min sin uso)", self.apagar_s // 60)

    # --- traducir ---------------------------------------------------------------------------------------------------

    def _uno(self, texto: str, contexto: list[str]) -> str:
        fondo = FONDO.format(contexto="\n".join(contexto[-CONTEXTO:]) or "-")
        cuerpo = {"messages": [{"role": "user", "content": HYMT.format(fondo=fondo, texto=texto)}],
                  "temperature": 0, "max_tokens": 600}
        req = urllib.request.Request(f"http://127.0.0.1:{self.puerto}/v1/chat/completions",
                                     json.dumps(cuerpo).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            tr = json.load(r)["choices"][0]["message"]["content"].strip()
        return tr.lower() if texto == texto.lower() else tr

    def traducir(self, textos: list[str], contexto: list[str], quien: str = "") -> list[str]:
        """Traduce en orden; cada mensaje lleva en el fondo la conversación y los anteriores de esta tanda.
        contexto: líneas «Nombre: texto» de lo último que se dijo (en el idioma original)."""
        with self.cerrojo:
            self._arrancar()
            salida, fondo = [], list(contexto)
            for texto in textos:
                salida.append(self._uno(texto, fondo) if texto.strip() else texto)
                fondo.append(f"{quien}: {texto}" if quien else texto)
            self.ultimo = time.monotonic()
            return salida
