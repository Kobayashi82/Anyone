"""La cola de eventos: uno cada vez (el PC genera de uno en uno), por prioridad y hora.

- Si el PC no está disponible, el evento vuelve a la cola con una espera que crece en cada intento. Si lo que tocaba
  tiene respaldo (un despertar con su mensaje de respaldo, una respuesta, un suceso) y el PC sigue sin estar cuando
  se acaba el margen, se aplica el respaldo: el mensaje que el personaje dejó escrito o «se ha cortado la señal».
  Lo que no tiene respaldo (crear la historia, el Director, volver tras un corte) espera al PC lo que haga falta.
- En horas de silencio, lo que el personaje diría por su cuenta se aplaza (juego.Aplazar).
- Cada poco pregunta al worker cómo está (encendido, GPU Swap con la GPU bloqueada por un juego…), para la página
  y para contestar lo pendiente cuando el PC vuelve.
- Avisa a las páginas abiertas (Bus → SSE) cuando algo cambia, y manda Web Push (navegador) y FCM (app de Android)
  de los mensajes que llegan a una partida que nadie está mirando.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time

from vps import fcm, juego, webpush
from vps.db import DB
from vps.worker_cliente import NoDisponible

log = logging.getLogger("motor")

# Espera antes del siguiente intento sin PC: base × 2^(intentos-1), hasta el tope
REINTENTO_BASE = {"apagado": 60, "ocupado": 30, "error": 60}
REINTENTO_TOPE = 600
REINTENTO_TOPE_RESPUESTA = 60  # el jugador espera
# Margen sin PC antes del respaldo (segundos desde el primer intento fallido)
MARGEN = {
    "respuesta": {"apagado": 3 * 60, "ocupado": 10 * 60, "error": 5 * 60},
    "suceso": {"apagado": 10 * 60, "ocupado": 30 * 60, "error": 15 * 60},
    "despertar": {"apagado": 5 * 60, "ocupado": 30 * 60, "error": 15 * 60},
}
SOLTAR_MARGEN = 5 * 60   # sin personajes en el comunicador ni eventos en este rato, el PC suelta el modelo
VIGILANCIA = 60          # cada cuánto se pregunta al worker cómo está
VIGILANCIA_SIN_PC = 20   # si no estaba disponible, más a menudo (para contestar en cuanto vuelva)

TEXTO_SISTEMA = {"sin_senal": {"es": "Se ha cortado la señal", "en": "The signal dropped"},
                 "fin": {"es": "Fin de la historia", "en": "The end"}}


class Bus:
    """Avisa a las páginas abiertas (SSE) de que algo ha cambiado en una partida. Solo desde el bucle de asyncio."""

    def __init__(self):
        self.oyentes: dict[int, set[asyncio.Queue]] = {}

    def suscribir(self, pid: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1)
        self.oyentes.setdefault(pid, set()).add(q)
        return q

    def baja(self, pid: int, q: asyncio.Queue):
        self.oyentes.get(pid, set()).discard(q)
        if not self.oyentes.get(pid):
            self.oyentes.pop(pid, None)

    def publicar(self, pid: int | None = None):
        """pid None: a todas (cambio de estado del PC)."""
        colas = [q for qs in self.oyentes.values() for q in qs] if pid is None else self.oyentes.get(pid, ())
        for q in list(colas):
            try:
                q.put_nowait(True)
            except asyncio.QueueFull:
                pass

    def mirando(self, pid: int) -> bool:
        """¿Hay una página con la partida abierta y visible? (La página cierra el SSE al ocultarse.)"""
        return bool(self.oyentes.get(pid))


def cargar_vapid(db: DB) -> webpush.Vapid:
    pem = db.ajuste("vapid_pem")
    if pem:
        return webpush.Vapid(pem.encode())
    v = webpush.Vapid()
    db.guardar_ajuste("vapid_pem", v.pem().decode())
    return v


class Motor:
    def __init__(self, db: DB, llms: dict):
        self.db, self.llms = db, llms
        self.aviso = asyncio.Event()
        self.bus = Bus()
        self.vapid = cargar_vapid(db)
        self.pc: dict = {"estado": "desconocido", "desde": time.time(), "detalle": ""}
        self.en_curso: dict | None = None
        # Lo que quedó a medias al pararse el servicio vuelve a la cola
        self.db.x("UPDATE eventos SET estado = 'pendiente' WHERE estado = 'haciendo'")

    def despertar(self):
        self.aviso.set()

    def _pc(self, estado: str, detalle: str = ""):
        antes = self.pc["estado"]
        if antes != estado:
            self.pc = {"estado": estado, "desde": time.time(), "detalle": detalle}
            log.info("PC: %s%s", estado, f" ({detalle})" if detalle else "")
            self.bus.publicar()
            if estado == "disponible" and juego.al_volver_el_pc(self.db, time.time()):
                self.despertar()
        else:
            self.pc["detalle"] = detalle

    # --- bucles ------------------------------------------------------------------------------------------------

    async def bucle(self):
        while True:
            await self.avisar()
            ev = self.db.siguiente_evento(time.time())
            if ev is None:
                self.aviso.clear()
                try:
                    await asyncio.wait_for(self.aviso.wait(), self._espera())
                except asyncio.TimeoutError:
                    pass
                continue
            await self._hacer(ev)

    def _espera(self) -> float:
        """Hasta el próximo evento o el próximo mensaje por avisar (como mucho 5 s, como poco 0,2)."""
        ahora = time.time()
        f = self.db.uno("SELECT MIN(t) AS t FROM (SELECT MIN(wake_at) AS t FROM eventos WHERE estado = 'pendiente' "
                        "UNION ALL SELECT MIN(enviado_at) FROM mensajes WHERE notificado = 0)")
        if f is None or f["t"] is None:
            return 5
        return max(0.2, min(5, f["t"] - ahora))

    async def vigilar(self):
        """Pregunta al worker cómo está, cuando no hay nada generándose (si lo hay, ya se sabe)."""
        estado = getattr(self.llms.get("fondo"), "estado", None)
        if estado is None:
            return
        while True:
            if self.en_curso is None:
                try:
                    d = await asyncio.to_thread(estado)
                except NoDisponible as e:
                    if e.motivo == "apagado" or self.pc["estado"] in ("desconocido", "disponible"):
                        self._pc(e.motivo, e.detalle)
                else:
                    if self.en_curso is None:
                        self._pc("ocupado", d["bloqueo"]) if d.get("bloqueo") else self._pc("disponible")
            await asyncio.sleep(VIGILANCIA if self.pc["estado"] == "disponible" else VIGILANCIA_SIN_PC)

    # --- un evento ---------------------------------------------------------------------------------------------

    async def _comprobar_pc(self, ev):
        """Antes de ponerse con un evento, ¿está el PC? (5 s como mucho.) Así, con el PC apagado, la página no
        enseña «escribiendo…» mientras se espera a que la petición de verdad caduque."""
        estado = getattr(self.llms.get("fondo"), "estado", None)
        if estado is None:
            return
        d = await asyncio.to_thread(estado)
        if d.get("bloqueo") and ev["tipo"] != "traducir":  # traducir va por la CPU: la GPU ocupada no importa
            raise NoDisponible("ocupado", d["bloqueo"])

    async def _hacer(self, ev):
        pid = ev["partida_id"]
        self.en_curso = {"evento": ev["id"], "partida": pid, "tipo": ev["tipo"], "desde": time.time()}
        try:
            await self._comprobar_pc(ev)
        except NoDisponible as e:
            try:
                a = juego.silencio(self.db, ev)  # de noche no toca de todas formas: ni intento ni respaldo
                if a:
                    self._aplazar(ev, a)
                else:
                    self.db.x("UPDATE eventos SET intentos = intentos + 1 WHERE id = ?", ev["id"])
                    await self._sin_pc(ev, e)
            finally:
                self.en_curso = None
                self.bus.publicar(pid)
            return
        self.db.x("UPDATE eventos SET estado = 'haciendo', intentos = intentos + 1 WHERE id = ?", ev["id"])
        self.bus.publicar(pid)
        try:
            await asyncio.to_thread(juego.atender, self.db, ev, self.llms)
        except juego.Aplazar as a:
            self.db.x("UPDATE eventos SET intentos = intentos - 1 WHERE id = ?", ev["id"])
            self._aplazar(ev, a)
        except NoDisponible as e:
            await self._sin_pc(ev, e)
        except Exception as e:  # noqa: BLE001 — un fallo de una partida no para la cola
            log.exception("evento %s (%s) ha fallado", ev["id"], ev["tipo"])
            self.db.x("UPDATE eventos SET estado = 'fallido', error = ?, hecho = ? WHERE id = ?",
                      f"{type(e).__name__}: {e}", time.time(), ev["id"])
            if ev["tipo"] == "biblia":
                self.db.guardar_partida(pid, estado="error")
            self._pc("disponible")
        else:
            self.db.x("UPDATE eventos SET estado = 'hecho', hecho = ?, error = NULL WHERE id = ?", time.time(), ev["id"])
            self._pc("disponible")
            await self._soltar_si_nada()
        finally:
            self.en_curso = None
            self.bus.publicar(pid)

    def _aplazar(self, ev, a: juego.Aplazar):
        self.db.x("UPDATE eventos SET estado = 'pendiente', wake_at = ?, payload_json = ? WHERE id = ?",
                  a.hasta, json.dumps(a.payload, ensure_ascii=False), ev["id"])
        log.info("evento %s (%s) aplazado por las horas de silencio", ev["id"], ev["tipo"])

    async def _soltar_si_nada(self):
        """Tras un evento: si no queda nada que generar en un rato (el personaje se ha ido), el PC suelta el modelo
        y GPU Swap lo descarga si nadie más lo usa. Si falla, no pasa nada: GPU Swap lo descarga al rato sin uso."""
        soltar = getattr(self.llms.get("fondo"), "soltar", None)
        if soltar is None or not juego.nada_pronto(self.db, time.time(), SOLTAR_MARGEN):
            return
        try:
            d = await asyncio.to_thread(soltar)
            log.info("nada pendiente: el PC suelta el modelo%s",
                     f" ({', '.join(d['descargados'])})" if d.get("descargados") else "")
        except NoDisponible as e:
            log.info("no he podido pedir al PC que suelte el modelo: %s", e)

    async def _sin_pc(self, ev, e: NoDisponible):
        ahora = time.time()
        self._pc(e.motivo, e.detalle)
        desde = ev["fallo_desde"] or ahora
        margen = MARGEN.get(ev["tipo"], {}).get(e.motivo) if juego.tiene_respaldo(ev) else None
        if margen is not None and ahora - desde >= margen:
            hecho = await asyncio.to_thread(juego.respaldo, self.db, ev, ahora)
            self.db.x("UPDATE eventos SET estado = 'hecho', hecho = ?, error = ? WHERE id = ?",
                      ahora, f"respaldo: {hecho} ({e})", ev["id"])
            log.info("evento %s (%s): sin PC desde hace %.0f s → %s", ev["id"], ev["tipo"], ahora - desde, hecho)
            return
        n = ev["intentos"] + 1
        tope = REINTENTO_TOPE_RESPUESTA if ev["tipo"] == "respuesta" else REINTENTO_TOPE
        espera = min(REINTENTO_BASE[e.motivo] * 2 ** (n - 1), tope)
        if margen is not None:  # que el último intento caiga justo al acabar el margen
            espera = max(5.0, min(espera, desde + margen - ahora))
        self.db.x("UPDATE eventos SET estado = 'pendiente', wake_at = ?, error = ?, fallo_desde = ? WHERE id = ?",
                  ahora + espera, str(e), desde, ev["id"])
        log.info("evento %s (%s) aplazado %.0f s: %s", ev["id"], ev["tipo"], espera, e)

    # --- avisos ------------------------------------------------------------------------------------------------

    async def avisar(self):
        """Mensajes del personaje (o del sistema) que ya han llegado y nadie ha visto: Web Push, uno por partida."""
        ahora = time.time()
        filas = self.db.q("SELECT m.id, m.partida_id, m.autor, m.texto, m.texto_es FROM mensajes m WHERE m.notificado = 0 "
                          "AND m.enviado_at <= ? ORDER BY m.enviado_at, m.id", ahora)
        if not filas:
            return
        por_partida: dict[int, list] = {}
        for f in filas:
            por_partida.setdefault(f["partida_id"], []).append(f)
        with self.db.cerrojo:
            for f in filas:
                self.db.x("UPDATE mensajes SET notificado = 1 WHERE id = ?", f["id"])
        for pid, msgs in por_partida.items():
            self.bus.publicar(pid)
            if self.bus.mirando(pid):
                continue
            await asyncio.to_thread(self._push, pid, msgs)

    def _push(self, pid: int, msgs: list):
        p = self.db.partida(pid)
        if p is None:
            return
        u = self.db.uno("SELECT idioma_ui FROM usuarios WHERE id = ?", p["usuario_id"])
        idioma = u["idioma_ui"] if u else "es"
        nombre = ((p["biblia"] or {}).get("personaje") or {}).get("nombre", "") or "Anyone?"
        ultimo = msgs[-1]
        texto = (TEXTO_SISTEMA.get(ultimo["texto"], {}).get(idioma, ultimo["texto"]) if ultimo["autor"] == "sistema"
                 else (ultimo["texto_es"] if idioma == "es" and ultimo["texto_es"] else ultimo["texto"]))
        datos = {"partida": pid, "titulo": nombre, "texto": texto, "n": len(msgs), "url": f"#/p/{pid}"}
        for s in self.db.q("SELECT * FROM suscripciones WHERE usuario_id = ?", p["usuario_id"]):
            try:
                webpush.enviar(self.vapid, dict(s), datos, tema=f"partida{pid}")
            except webpush.Caducada:
                self.db.x("DELETE FROM suscripciones WHERE id = ?", s["id"])
                log.info("suscripción %s caducada: borrada", s["id"])
            except Exception as e:  # noqa: BLE001 — un aviso que no sale no para nada
                log.warning("push a la suscripción %s: %s", s["id"], e)
        self.avisar_app(p["usuario_id"], datos, pid)

    def avisar_app(self, usuario_id: int, datos: dict, pid: int | None = None) -> int:
        """FCM a cada móvil con la app de esa persona. Cada aviso lleva un id de entrega al azar que la app devuelve
        al recibirlo (api/push/recibido). Devuelve cuántos han salido."""
        if not fcm.disponible():
            return 0
        n = 0
        for d in self.db.q("SELECT id, token_fcm FROM dispositivos WHERE usuario_id = ?", usuario_id):
            entrega = secrets.token_urlsafe(12)
            try:
                fcm.enviar(d["token_fcm"], {**datos, "id": entrega}, colapso=f"partida{pid}" if pid else None)
            except fcm.Caducado:
                self.db.x("DELETE FROM dispositivos WHERE id = ?", d["id"])
                log.info("dispositivo %s caducado: borrado", d["id"])
                continue
            except Exception as e:  # noqa: BLE001
                log.warning("FCM al dispositivo %s: %s", d["id"], e)
                continue
            self.db.x("INSERT INTO entregas (id, dispositivo_id, partida_id, enviado) VALUES (?, ?, ?, ?)",
                      entrega, d["id"], pid, time.time())
            n += 1
        return n
