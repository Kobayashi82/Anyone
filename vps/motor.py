"""La cola de eventos: uno cada vez (el PC genera de uno en uno), por prioridad y hora.

Si el PC no está disponible, el evento vuelve a la cola para más tarde. (Respaldos, «sin señal» y reintentos con
margen llegan en la fase 2.)
"""

from __future__ import annotations

import asyncio
import logging
import time

from vps import juego
from vps.db import DB
from vps.worker_cliente import NoDisponible

log = logging.getLogger("motor")

# Segundos hasta el siguiente intento cuando el PC no está disponible
REINTENTO = {"apagado": 120, "ocupado": 60, "error": 120}
REINTENTO_RESPUESTA = {"apagado": 60, "ocupado": 20, "error": 60}


class Motor:
    def __init__(self, db: DB, llms: dict):
        self.db, self.llms = db, llms
        self.aviso = asyncio.Event()
        self.pc: dict = {"estado": "desconocido", "desde": time.time(), "detalle": ""}
        self.en_curso: dict | None = None
        # Lo que quedó a medias al pararse el servicio vuelve a la cola
        self.db.x("UPDATE eventos SET estado = 'pendiente' WHERE estado = 'haciendo'")

    def despertar(self):
        self.aviso.set()

    def _pc(self, estado: str, detalle: str = ""):
        if self.pc["estado"] != estado:
            self.pc = {"estado": estado, "desde": time.time(), "detalle": detalle}
        else:
            self.pc["detalle"] = detalle

    async def bucle(self):
        while True:
            ev = self.db.siguiente_evento(time.time())
            if ev is None:
                self.aviso.clear()
                try:
                    await asyncio.wait_for(self.aviso.wait(), 5)
                except asyncio.TimeoutError:
                    pass
                continue
            await self._hacer(ev)

    async def _hacer(self, ev):
        self.db.x("UPDATE eventos SET estado = 'haciendo', intentos = intentos + 1 WHERE id = ?", ev["id"])
        self.en_curso = {"evento": ev["id"], "partida": ev["partida_id"], "tipo": ev["tipo"], "desde": time.time()}
        try:
            await asyncio.to_thread(juego.atender, self.db, ev, self.llms)
        except NoDisponible as e:
            espera = (REINTENTO_RESPUESTA if ev["tipo"] == "respuesta" else REINTENTO)[e.motivo]
            self.db.x("UPDATE eventos SET estado = 'pendiente', wake_at = ?, error = ? WHERE id = ?",
                      time.time() + espera, str(e), ev["id"])
            self._pc(e.motivo, e.detalle)
            log.info("evento %s (%s) aplazado %s s: %s", ev["id"], ev["tipo"], espera, e)
        except Exception as e:  # noqa: BLE001 — un fallo de una partida no para la cola
            log.exception("evento %s (%s) ha fallado", ev["id"], ev["tipo"])
            self.db.x("UPDATE eventos SET estado = 'fallido', error = ?, hecho = ? WHERE id = ?",
                      f"{type(e).__name__}: {e}", time.time(), ev["id"])
            if ev["tipo"] == "biblia":
                self.db.guardar_partida(ev["partida_id"], estado="error")
            self._pc("disponible")
        else:
            self.db.x("UPDATE eventos SET estado = 'hecho', hecho = ?, error = NULL WHERE id = ?", time.time(), ev["id"])
            self._pc("disponible")
        finally:
            self.en_curso = None
