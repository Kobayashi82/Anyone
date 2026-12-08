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
    leido_por_personaje INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mensajes_partida ON mensajes(partida_id, id);
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY,
    partida_id INTEGER NOT NULL REFERENCES partidas(id),
    tipo TEXT NOT NULL,                -- biblia | respuesta | despertar | director | suceso
    wake_at REAL NOT NULL,
    prioridad INTEGER NOT NULL,        -- 1 respuesta, 2 despertar/suceso, 3 director, 4 biblia
    payload_json TEXT NOT NULL DEFAULT '{}',
    estado TEXT NOT NULL DEFAULT 'pendiente',   -- pendiente | haciendo | hecho | fallido | cancelado
    intentos INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    creado REAL NOT NULL,
    hecho REAL
);
CREATE INDEX IF NOT EXISTS eventos_cola ON eventos(estado, wake_at);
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

PRIORIDAD = {"respuesta": 1, "despertar": 2, "suceso": 2, "director": 3, "biblia": 4}


class DB:
    def __init__(self, ruta: str | Path):
        self.con = sqlite3.connect(str(ruta), check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript(ESQUEMA)
        self.cerrojo = threading.RLock()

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

    def nueva_partida(self, usuario_id: int, brief: dict, idioma: str = "en") -> int:
        ahora = time.time()
        with self.cerrojo:
            pid = self.x("INSERT INTO partidas (usuario_id, estado, idioma, creada, actualizada, brief_json) "
                         "VALUES (?, 'creando', ?, ?, ?, ?)", usuario_id, idioma, ahora, ahora, json.dumps(brief))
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

    # --- mensajes ----------------------------------------------------------------------------------------------

    def mensaje(self, pid: int, autor: str, texto: str, enviado_at: float | None = None, leido: bool = False) -> int:
        ahora = time.time()
        return self.x("INSERT INTO mensajes (partida_id, autor, texto, creado_at, enviado_at, leido_por_personaje) "
                      "VALUES (?, ?, ?, ?, ?, ?)", pid, autor, texto, ahora, enviado_at or ahora, int(leido))

    def no_leidos(self, pid: int) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM mensajes WHERE partida_id = ? AND autor = 'jugador' AND leido_por_personaje = 0 "
                      "ORDER BY id", pid)

    def marcar_leidos(self, ids: list[int]):
        with self.cerrojo:
            for i in ids:
                self.x("UPDATE mensajes SET leido_por_personaje = 1 WHERE id = ?", i)

    # --- eventos -----------------------------------------------------------------------------------------------

    def nuevo_evento(self, pid: int, tipo: str, wake_at: float, payload: dict | None = None) -> int:
        return self.x("INSERT INTO eventos (partida_id, tipo, wake_at, prioridad, payload_json, creado) "
                      "VALUES (?, ?, ?, ?, ?, ?)", pid, tipo, wake_at, PRIORIDAD[tipo],
                      json.dumps(payload or {}, ensure_ascii=False), time.time())

    def pendiente(self, pid: int, tipo: str) -> sqlite3.Row | None:
        return self.uno("SELECT * FROM eventos WHERE partida_id = ? AND tipo = ? AND estado IN ('pendiente', 'haciendo')"
                        " ORDER BY wake_at LIMIT 1", pid, tipo)

    def siguiente_evento(self, ahora: float) -> sqlite3.Row | None:
        return self.uno("SELECT * FROM eventos WHERE estado = 'pendiente' AND wake_at <= ? "
                        "ORDER BY prioridad, wake_at LIMIT 1", ahora)
