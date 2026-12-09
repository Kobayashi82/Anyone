"""Worker IA del PC: el VPS le pide generaciones por WireGuard y él las hace con el modelo de texto (Qwen4 en Strata), de una en una.

No guarda nada ni sabe nada del juego: recibe mensajes + esquema y devuelve el JSON. Escucha solo en la IP de
WireGuard (10.0.0.2) y pide una clave compartida (cabecera Authorization: Bearer). La GPU la reparte GPU Swap: si
no da turno (juego, pausa, GPU ocupada demasiado tiempo), contesta 503 {"ocupado": motivo} y el VPS decide.

    POST /generar  {mensajes, esquema, pensar, nombre?, max_tokens?, prioridad: "rapida"|"fondo"}
    GET  /estado   lo que lleva hecho y `bloqueo`: si GPU Swap tiene la GPU bloqueada (juego, pausa), el motivo
    POST /soltar   el VPS no tiene nada que generar en un rato: GPU Swap descarga el modelo si nadie más lo usa
    POST /traducir {textos, contexto, quien}: mensajes al español con Hy-MT2 en CPU (pc/traductor.py)

Configuración en data/worker.json (se crea con una clave al azar la primera vez):
    {"host": "10.0.0.2", "puerto": 8097, "clave": "..."}

    uv run python -m pc.worker
"""

from __future__ import annotations

import hmac
import json
import logging
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pc import gpuswap_cliente
from pc.gpuswap_cliente import Denegado
from pc.llm import LLM, MODELO, Cortado, recurso
from pc.traductor import Traductor

DATOS = Path(__file__).resolve().parent.parent / "data"
CONFIG = DATOS / "worker.json"
PRIORIDADES = {"rapida", "fondo"}
# Lo más que se espera turno en GPU Swap antes de decirle al VPS que está ocupado
ESPERA_MAX = {"rapida": 45, "fondo": 600}

log = logging.getLogger("worker")
cola = threading.Lock()  # una generación cada vez
estado = {"generando": None, "desde": None, "hechas": 0, "ocupado": 0, "errores": 0, "arranque": time.time()}


def config() -> dict:
    if CONFIG.exists():
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    DATOS.mkdir(exist_ok=True)
    c = {"host": "10.0.0.2", "puerto": 8097, "clave": secrets.token_urlsafe(32)}
    CONFIG.write_text(json.dumps(c, indent=1), encoding="utf-8")
    return c


def bloqueo() -> str | None:
    """Si GPU Swap no daría turno ahora (juego, pausa), el motivo. Sin GPU Swap en marcha, None."""
    try:
        d = gpuswap_cliente._llamar(gpuswap_cliente.URL, "GET", "/estado", timeout=2)
    except OSError:
        return None
    if d.get("bloqueo"):
        return d["bloqueo"] + (f" ({d['juego_exe']})" if d.get("juego_exe") else "")
    return None


def generar(peticion: dict) -> tuple[int, dict]:
    prioridad = peticion.get("prioridad", "fondo")
    if prioridad not in PRIORIDADES:
        return 400, {"error": "prioridad"}
    llm = LLM(prioridad=prioridad, registro=False, insistir=False, espera_max=ESPERA_MAX[prioridad])
    with cola:
        estado["generando"], estado["desde"] = peticion.get("nombre", "?"), time.time()
        try:
            r = llm(peticion["mensajes"], peticion["esquema"], pensar=bool(peticion.get("pensar")),
                    nombre=peticion.get("nombre", "respuesta"), max_tokens=int(peticion.get("max_tokens", 6000)))
        except (Denegado, Cortado) as e:
            estado["ocupado"] += 1
            motivo = getattr(e, "motivo", None) or str(e) or "cortado"
            log.info("ocupado (%s): %s", prioridad, motivo)
            return 503, {"ocupado": motivo}
        except Exception as e:  # noqa: BLE001 — Llama-Swap caído, etc.: que el VPS lo reintente
            estado["errores"] += 1
            log.exception("error generando")
            return 502, {"error": str(e)}
        finally:
            estado["generando"] = estado["desde"] = None
    estado["hechas"] += 1
    log.info("%s %s: %.1f s, %d tokens", prioridad, r.nombre, r.segundos, r.tokens_salida)
    return 200, {"datos": r.datos, "segundos": round(r.segundos, 2), "tokens_entrada": r.tokens_entrada,
                 "tokens_salida": r.tokens_salida, "fin": r.fin}


_traductor: Traductor | None = None


def traducir(peticion: dict) -> tuple[int, dict]:
    global _traductor
    textos, contexto = peticion.get("textos"), peticion.get("contexto", [])
    if not isinstance(textos, list) or not all(isinstance(t, str) for t in textos) or not isinstance(contexto, list):
        return 400, {"error": "petición"}
    if _traductor is None:
        _traductor = Traductor()
    t0 = time.time()
    try:
        salida = _traductor.traducir(textos, [str(c) for c in contexto], str(peticion.get("quien", "")))
    except Exception as e:  # noqa: BLE001 — que el VPS lo reintente
        estado["errores"] += 1
        log.exception("error traduciendo")
        return 502, {"error": str(e)}
    log.info("traducidos %d mensajes en %.1f s", len(textos), time.time() - t0)
    return 200, {"traducciones": salida}


def soltar() -> tuple[int, dict]:
    """Nada que hacer en un rato (el personaje se ha ido): que GPU Swap descargue el modelo si nadie más lo usa."""
    if estado["generando"]:
        return 200, {"descargados": []}
    hechos = gpuswap_cliente.suelto("anyone", [recurso(MODELO)])
    if hechos:
        log.info("modelo suelto: %s", ", ".join(hechos))
    return 200, {"descargados": hechos or []}


class Manejador(BaseHTTPRequestHandler):
    clave = ""

    def _responder(self, codigo: int, datos: dict):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _autorizado(self) -> bool:
        dada = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        return hmac.compare_digest(dada.encode(), self.clave.encode())

    def do_GET(self):
        if not self._autorizado():
            return self._responder(401, {"error": "clave"})
        if self.path == "/estado":
            return self._responder(200, dict(estado, bloqueo=bloqueo()))
        self._responder(404, {"error": "ruta"})

    def do_POST(self):
        if not self._autorizado():
            return self._responder(401, {"error": "clave"})
        if self.path == "/soltar":
            return self._responder(*soltar())
        if self.path not in ("/generar", "/traducir"):
            return self._responder(404, {"error": "ruta"})
        try:
            peticion = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if self.path == "/traducir":
                return self._responder(*traducir(peticion))
            peticion["mensajes"], peticion["esquema"]  # noqa: B018 — obligatorios
        except (ValueError, KeyError, TypeError):
            return self._responder(400, {"error": "petición"})
        self._responder(*generar(peticion))

    def log_message(self, formato, *args):  # el registro propio ya dice lo importante
        pass


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    c = config()
    Manejador.clave = c["clave"]
    # La IP de WireGuard puede tardar en existir al arrancar Windows: se reintenta
    while True:
        try:
            servidor = ThreadingHTTPServer((c["host"], c["puerto"]), Manejador)
            break
        except OSError as e:
            log.warning("no puedo escuchar en %s:%s (%s); reintento en 30 s", c["host"], c["puerto"], e)
            time.sleep(30)
    servidor.daemon_threads = True
    log.info("worker escuchando en %s:%s (%s)", c["host"], c["puerto"], socket.gethostname())
    servidor.serve_forever()


if __name__ == "__main__":
    main()
