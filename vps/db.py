"""Base de datos SQLite del orquestador. Todo lo de la partida (biblia, estado, memoria, brief) va en JSON.

Una sola conexión con un cerrojo: el tráfico es poco y así no hay sorpresas con hilos.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE,
    idioma_ui TEXT NOT NULL DEFAULT 'es',
    creado REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sesiones (
    id INTEGER PRIMARY KEY,
    huella TEXT NOT NULL UNIQUE,       -- SHA-256 de la clave de sesión (la clave solo la tiene el navegador)
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    dispositivo TEXT NOT NULL DEFAULT '',
    creada REAL NOT NULL,
    usada REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS invitaciones (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE,
    de_usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    creada REAL NOT NULL,
    caduca REAL NOT NULL,
    usada_por INTEGER REFERENCES usuarios(id),
    usada_at REAL
);
CREATE TABLE IF NOT EXISTS dispositivos (
    id INTEGER PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    token_fcm TEXT NOT NULL,
    creado REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS partidas (
    id INTEGER PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    titulo TEXT NOT NULL DEFAULT '',
    estado TEXT NOT NULL,              -- creando | activa | terminada | error
    idioma TEXT NOT NULL DEFAULT 'en',
    creada REAL NOT NULL,
    actualizada REAL NOT NULL,
    terminada REAL,
    biblia_json TEXT,
    estado_mundo_json TEXT,
    memoria_json TEXT,
    brief_json TEXT NOT NULL,
    revision_json TEXT,
    partida_anterior_id INTEGER REFERENCES partidas(id)
);
CREATE TABLE IF NOT EXISTS mensajes (
    id INTEGER PRIMARY KEY,
    partida_id INTEGER NOT NULL REFERENCES partidas(id),
    autor TEXT NOT NULL,               -- personaje | jugador | sistema
    texto TEXT NOT NULL,
    imagen_path TEXT,
    creado_at REAL NOT NULL,
    enviado_at REAL NOT NULL,          -- desde cuándo lo ve el jugador (los del personaje llegan con su retraso)
    entregado INTEGER NOT NULL DEFAULT 0,
    leido_por_personaje INTEGER NOT NULL DEFAULT 0,
    recibido_at REAL,                  -- del jugador: cuándo llegó al dispositivo del personaje (✓✓)
    leido_at REAL,                     -- del jugador: cuándo lo leyó el personaje (✓✓ en color)
    perdido INTEGER NOT NULL DEFAULT 0, -- del jugador: canal directo sin nadie escuchando, no le llega nunca
    notificado INTEGER NOT NULL DEFAULT 0  -- del personaje o del sistema: ya avisado (o visto en la página)
);
CREATE INDEX IF NOT EXISTS mensajes_partida ON mensajes(partida_id, id);
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY,
    partida_id INTEGER NOT NULL REFERENCES partidas(id),
    tipo TEXT NOT NULL,                -- biblia | respuesta | despertar | director | suceso | final | resumen
    wake_at REAL NOT NULL,
    prioridad INTEGER NOT NULL,        -- 1 respuesta, 2 despertar/suceso/final, 3 director, 4 biblia, 5 resumen
    payload_json TEXT NOT NULL DEFAULT '{}',
    estado TEXT NOT NULL DEFAULT 'pendiente',   -- pendiente | haciendo | hecho | fallido | cancelado | pausado (sin acceso)
    intentos INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    creado REAL NOT NULL,
    hecho REAL,
    fallo_desde REAL                   -- primer intento sin PC (para el margen antes del respaldo)
);
CREATE INDEX IF NOT EXISTS eventos_cola ON eventos(estado, wake_at);
CREATE TABLE IF NOT EXISTS suscripciones (
    id INTEGER PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    endpoint TEXT NOT NULL UNIQUE,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    creado REAL NOT NULL
);
-- Avisos por FCM a la app de Android: cada uno con un id al azar que la app devuelve al recibirlo
CREATE TABLE IF NOT EXISTS entregas (
    id TEXT PRIMARY KEY,
    dispositivo_id INTEGER NOT NULL,
    partida_id INTEGER,
    enviado REAL NOT NULL,
    recibido REAL
);
CREATE TABLE IF NOT EXISTS ajustes (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tiradas (
    id INTEGER PRIMARY KEY,
    partida_id INTEGER NOT NULL REFERENCES partidas(id),
    accion TEXT NOT NULL,
    riesgo TEXT NOT NULL,
    resultado TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS retos (
    id INTEGER PRIMARY KEY,
    partida_id INTEGER NOT NULL REFERENCES partidas(id),
    tipo TEXT NOT NULL,
    reto_json TEXT NOT NULL,
    solucion_calculada REAL,
    creado_at REAL NOT NULL,
    entregado_at REAL,
    vence_at REAL,
    respuesta_jugador TEXT,
    respondido_at REAL,
    resultado TEXT,
    aplicado INTEGER NOT NULL DEFAULT 0
);
"""

PRIORIDAD = {"respuesta": 1, "despertar": 2, "suceso": 2, "final": 2, "espera": 2, "director": 3, "biblia": 4, "resumen": 5, "traducir": 5}


class DB:
    def __init__(self, ruta: str | Path):
        self.con = sqlite3.connect(str(ruta), check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript(ESQUEMA)
        self.cerrojo = threading.RLock()
        self._migrar()

    def _migrar(self):
        """Columnas nuevas en bases de datos creadas antes (CREATE TABLE IF NOT EXISTS no las añade)."""
        nuevas = {"mensajes": {"recibido_at": "REAL", "leido_at": "REAL", "perdido": "INTEGER NOT NULL DEFAULT 0",
                               "notificado": "INTEGER NOT NULL DEFAULT 0", "original": "TEXT", "texto_es": "TEXT"},
                  "eventos": {"fallo_desde": "REAL"},
                  "partidas": {"compartir": "TEXT"},
                  "usuarios": {"clave_hash": "TEXT", "admin": "INTEGER NOT NULL DEFAULT 0",
                               "bloqueado": "INTEGER NOT NULL DEFAULT 0"}}
        for tabla, columnas in nuevas.items():
            hay = {f["name"] for f in self.con.execute(f"PRAGMA table_info({tabla})")}
            for col, tipo in columnas.items():
                if col not in hay:
                    self.con.execute(f"ALTER TABLE {tabla} ADD COLUMN {col} {tipo}")
                    if (tabla, col) == ("usuarios", "admin"):  # los de antes entraban por Authelia: el dueño
                        self.con.execute("UPDATE usuarios SET admin = 1")
                    if (tabla, col) == ("mensajes", "notificado"):  # lo de antes no se avisa
                        self.con.execute("UPDATE mensajes SET notificado = 1")
                    if (tabla, col) == ("mensajes", "texto_es"):  # «original» (9-dic) se usó una hora: texto = inglés
                        self.con.execute("UPDATE mensajes SET texto_es = texto, texto = original WHERE original IS NOT NULL")
                    if (tabla, col) == ("mensajes", "leido_at"):
                        self.con.execute("UPDATE mensajes SET recibido_at = enviado_at, leido_at = enviado_at "
                                         "WHERE autor = 'jugador' AND leido_por_personaje = 1")
        self.con.execute("CREATE INDEX IF NOT EXISTS mensajes_aviso ON mensajes(notificado, enviado_at)")
        self.con.execute("CREATE UNIQUE INDEX IF NOT EXISTS partidas_compartir ON partidas(compartir)")
        self.con.execute("CREATE UNIQUE INDEX IF NOT EXISTS dispositivos_token ON dispositivos(token_fcm)")

    def q(self, sql: str, *args) -> list[sqlite3.Row]:
        with self.cerrojo:
            return self.con.execute(sql, args).fetchall()

    def uno(self, sql: str, *args) -> sqlite3.Row | None:
        filas = self.q(sql, *args)
        return filas[0] if filas else None

    def x(self, sql: str, *args) -> int:
        with self.cerrojo:
            return self.con.execute(sql, args).lastrowid

    # --- usuarios ----------------------------------------------------------------------------------------------

    def usuario(self, nombre: str) -> sqlite3.Row:
        with self.cerrojo:
            u = self.uno("SELECT * FROM usuarios WHERE nombre = ?", nombre)
            if u is None:
                self.x("INSERT INTO usuarios (nombre, creado) VALUES (?, ?)", nombre, time.time())
                u = self.uno("SELECT * FROM usuarios WHERE nombre = ?", nombre)
            return u

    # --- partidas ----------------------------------------------------------------------------------------------

    def nueva_partida(self, usuario_id: int, brief: dict, idioma: str = "en", anterior: int | None = None) -> int:
        """anterior: la partida que esta continúa."""
        ahora = time.time()
        with self.cerrojo:
            pid = self.x("INSERT INTO partidas (usuario_id, estado, idioma, creada, actualizada, brief_json, "
                         "partida_anterior_id) VALUES (?, 'creando', ?, ?, ?, ?, ?)", usuario_id, idioma, ahora, ahora,
                         json.dumps(brief), anterior)
            self.nuevo_evento(pid, "biblia", ahora)
        return pid

    def partida(self, pid: int) -> dict | None:
        f = self.uno("SELECT * FROM partidas WHERE id = ?", pid)
        if f is None:
            return None
        p = dict(f)
        for k in ("biblia", "estado_mundo", "memoria", "brief", "revision"):
            v = p.pop(f"{k}_json")
            p[k] = json.loads(v) if v else None
        return p

    def guardar_partida(self, pid: int, **campos):
        """campos: titulo, estado, biblia, estado_mundo, memoria, revision, terminada (los dict se guardan en JSON)."""
        sets, args = [], []
        for k, v in campos.items():
            if k in ("biblia", "estado_mundo", "memoria", "revision"):
                k, v = f"{k}_json", json.dumps(v, ensure_ascii=False)
            sets.append(f"{k} = ?")
            args.append(v)
        sets.append("actualizada = ?")
        args.append(time.time())
        self.x(f"UPDATE partidas SET {', '.join(sets)} WHERE id = ?", *args, pid)

    def partida_compartida(self, clave: str) -> dict | None:
        """La partida que se ve con este enlace (compartir: una clave larga al azar; NULL si no se comparte)."""
        f = self.uno("SELECT id FROM partidas WHERE compartir = ?", clave) if clave else None
        return self.partida(f["id"]) if f else None

    def borrar_partida(self, pid: int):
        """Fuera del todo: mensajes, eventos, tiradas, retos y la partida. Su continuación, si la hay, se queda
        sin «anterior»."""
        with self.cerrojo:
            self.con.execute("BEGIN")
            try:
                for tabla in ("mensajes", "eventos", "tiradas", "retos"):
                    self.con.execute(f"DELETE FROM {tabla} WHERE partida_id = ?", (pid,))
                self.con.execute("UPDATE partidas SET partida_anterior_id = NULL WHERE partida_anterior_id = ?", (pid,))
                self.con.execute("DELETE FROM partidas WHERE id = ?", (pid,))
                self.con.execute("COMMIT")
            except BaseException:
                self.con.execute("ROLLBACK")
                raise

    def borrar_usuario(self, uid: int):
        """Una persona fuera del todo: sus partidas (con todo lo suyo), sesiones, avisos e invitaciones."""
        with self.cerrojo:
            for f in self.q("SELECT id FROM partidas WHERE usuario_id = ?", uid):
                self.borrar_partida(f["id"])
            self.con.execute("BEGIN")
            try:
                self.con.execute("DELETE FROM entregas WHERE dispositivo_id IN "
                                 "(SELECT id FROM dispositivos WHERE usuario_id = ?)", (uid,))
                for tabla in ("sesiones", "dispositivos", "suscripciones"):
                    self.con.execute(f"DELETE FROM {tabla} WHERE usuario_id = ?", (uid,))
                self.con.execute("DELETE FROM invitaciones WHERE usada_por = ? OR de_usuario_id = ?", (uid, uid))
                self.con.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
                self.con.execute("COMMIT")
            except BaseException:
                self.con.execute("ROLLBACK")
                raise

    # --- mensajes ----------------------------------------------------------------------------------------------

    def mensaje(self, pid: int, autor: str, texto: str, enviado_at: float | None = None, *,
                recibido_at: float | None = None, perdido: bool = False, texto_es: str | None = None,
                leido_at: float | None = None) -> int:
        """texto: tal cual (lo del personaje, en inglés: lo que ve el modelo); texto_es: su traducción, si ya la hay.
        leido_at: del jugador, cuándo lo verá leído (puede ser futuro). No cuenta como leído por el modelo: eso es
        leido_por_personaje, que se pone al contestarlo."""
        ahora = time.time()
        return self.x("INSERT INTO mensajes (partida_id, autor, texto, creado_at, enviado_at, recibido_at, perdido, "
                      "notificado, texto_es, leido_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", pid, autor, texto, ahora,
                      enviado_at or ahora, recibido_at, int(perdido), int(autor == "jugador"), texto_es, leido_at)

    def no_leidos(self, pid: int) -> list[sqlite3.Row]:
        """Lo que el jugador escribió y el personaje aún no ha leído (sin los perdidos: esos no le llegan nunca)."""
        return self.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'jugador' AND leido_por_personaje = 0 "
                      "AND perdido = 0 ORDER BY id", pid)

    def marcar_leidos(self, ids: list[int], ahora: float | None = None):
        ahora = ahora or time.time()
        with self.cerrojo:
            for i in ids:
                self.x("UPDATE mensajes SET leido_por_personaje = 1, leido_at = MIN(COALESCE(leido_at, ?), ?), "
                       "recibido_at = COALESCE(recibido_at, ?) WHERE id = ?", ahora, ahora, ahora, i)

    def marcar_recibidos(self, pid: int, ahora: float):
        """Lo pendiente llega al dispositivo del personaje (✓✓)."""
        self.x("UPDATE mensajes SET recibido_at = ? WHERE partida_id = ? AND autor = 'jugador' AND perdido = 0 "
               "AND recibido_at IS NULL", ahora, pid)

    # --- ajustes -----------------------------------------------------------------------------------------------

    def ajuste(self, clave: str) -> str | None:
        f = self.uno("SELECT valor FROM ajustes WHERE clave = ?", clave)
        return f["valor"] if f else None

    def guardar_ajuste(self, clave: str, valor: str):
        self.x("INSERT INTO ajustes (clave, valor) VALUES (?, ?) ON CONFLICT(clave) DO UPDATE SET valor = ?",
               clave, valor, valor)

    # --- eventos -----------------------------------------------------------------------------------------------

    def nuevo_evento(self, pid: int, tipo: str, wake_at: float, payload: dict | None = None) -> int:
        """Si la persona está sin acceso (cuentas.quitar_acceso), el evento nace «pausado»."""
        bloqueado = self.uno("SELECT 1 FROM partidas p JOIN usuarios u ON u.id = p.usuario_id "
                             "WHERE p.id = ? AND u.bloqueado = 1", pid)
        return self.x("INSERT INTO eventos (partida_id, tipo, wake_at, prioridad, payload_json, creado, estado) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", pid, tipo, wake_at, PRIORIDAD[tipo],
                      json.dumps(payload or {}, ensure_ascii=False), time.time(),
                      "pausado" if bloqueado else "pendiente")

    def pendiente(self, pid: int, tipo: str) -> sqlite3.Row | None:
        return self.uno("SELECT * FROM eventos WHERE partida_id = ? AND tipo = ? AND estado IN ('pendiente', 'haciendo', 'pausado')"
                        " ORDER BY wake_at LIMIT 1", pid, tipo)

    def siguiente_evento(self, ahora: float) -> sqlite3.Row | None:
        return self.uno("SELECT * FROM eventos WHERE estado = 'pendiente' AND wake_at <= ? "
                        "ORDER BY prioridad, wake_at LIMIT 1", ahora)
