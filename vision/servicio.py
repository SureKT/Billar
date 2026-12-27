"""Servicio en directo: cámara → tiros → turnos en la app.

Lee el stream de MediaMTX, sigue la partida (tiros.py) y, por cada tiro, registra el
turno en la partida en curso de la app (POST /partidas/{id}/turnos), igual que el
formulario del frontend: jugador = siguiente_jugador_id, bola_en_mano de la partida, y
la app aplica sus reglas (blanca dentro, bola 8 ilegal, grupos, siguiente jugador...).

Variables de entorno:
    VISION_FUENTE     rtsp://127.0.0.1:8554/mesa
    VISION_API        http://127.0.0.1:8020/api
    VISION_REGISTRAR  0 = modo sombra (solo anota), 1 = registra turnos en la app
    VISION_EVENTOS    carpeta para fichas/registro de eventos (/srv/billar/videos/eventos)
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import cv2

from analizar_video import ficha
from tiros import OBS_HZ, Evento, SeguidorPartida

FUENTE = os.environ.get("VISION_FUENTE", "rtsp://127.0.0.1:8554/mesa")
API = os.environ.get("VISION_API", "http://127.0.0.1:8020/api").rstrip("/")
REGISTRAR = os.environ.get("VISION_REGISTRAR", "0") == "1"
CARPETA = Path(os.environ.get("VISION_EVENTOS", "/srv/billar/videos/eventos"))

log = logging.getLogger("vision")


class LectorUltimo:
    """Lee el stream en un hilo y se queda solo con el último fotograma (sin retraso
    acumulado si el análisis va más lento que el vídeo). Reconecta solo."""

    def __init__(self, fuente: str):
        self.fuente = fuente
        self._fot = None
        self._t = 0.0
        self._lock = threading.Lock()
        self.conectado = False
        threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self) -> None:
        while True:
            cap = cv2.VideoCapture(self.fuente, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                self.conectado = False
                time.sleep(5)
                continue
            log.info("stream conectado: %s", self.fuente)
            self.conectado = True
            while True:
                ok, f = cap.read()
                if not ok:
                    break
                with self._lock:
                    self._fot, self._t = f, time.monotonic()
            cap.release()
            self.conectado = False
            log.warning("stream perdido; reintento en 5 s")
            time.sleep(5)

    def ultimo(self):
        with self._lock:
            return self._fot, self._t


def _api(metodo: str, ruta: str, datos: dict | None = None):
    req = urllib.request.Request(
        API + ruta, method=metodo,
        data=json.dumps(datos).encode() if datos is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"null")


def partida_en_curso() -> dict | None:
    partidas = _api("GET", "/partidas")
    en_curso = [p for p in partidas if p.get("estado") == "en_curso"]
    if not en_curso:
        return None
    return max(en_curso, key=lambda p: p["fecha"])  # la más reciente


class Enlace:
    """Partida de la app que corresponde a la partida que se ve en la mesa.

    Solo se enlaza al ver el saque con una partida en curso SIN turnos: así nunca se
    escriben tiros en una partida vieja que se quedó sin cerrar en la app.
    """

    def __init__(self) -> None:
        self.partida_id: int | None = None


def registrar(ev: Evento, enlace: Enlace) -> dict:
    """Registra el tiro como turno. Devuelve un resumen de lo hecho (o lo que se haría)."""
    p = partida_en_curso()
    if p is None:
        enlace.partida_id = None
        return {"accion": "ninguna", "motivo": "no hay partida en curso"}
    if ev.saque:
        turnos = _api("GET", f"/partidas/{p['id']}/turnos")
        # En sombra el saque lo apunta la persona a mano y puede ir por delante de la cámara
        if turnos and REGISTRAR:
            return {"accion": "ninguna", "motivo": f"saque visto, pero la partida {p['id']} ya tiene "
                    f"{len(turnos)} turnos: crea la partida en la app antes de sacar"}
        enlace.partida_id = p["id"]
    elif enlace.partida_id != p["id"]:
        return {"accion": "ninguna", "motivo": f"la partida {p['id']} no empezó con un saque visto por la cámara"}
    datos = {
        "jugador_id": p["siguiente_jugador_id"],
        "bolas_metidas": ev.metidas,
        "falta_id": None,
        "falta_ids": [],
        "bola_en_mano": bool(p.get("bola_en_mano")),
    }
    if not REGISTRAR:
        return {"accion": "sombra", "partida": p["id"], "turno": datos}
    r = _api("POST", f"/partidas/{p['id']}/turnos", datos)
    return {"accion": "registrado", "partida": p["id"], "turno": datos, "respuesta": {
        k: r.get(k) for k in ("numero", "repite", "partida_finalizada", "siguiente_jugador_id")}}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    CARPETA.mkdir(parents=True, exist_ok=True)
    log.info("modo %s · fuente %s · api %s", "REGISTRO" if REGISTRAR else "SOMBRA", FUENTE, API)
    lector = LectorUltimo(FUENTE)
    seg = SeguidorPartida(guardar_miniaturas=True)
    periodo = 1.0 / OBS_HZ
    t_ultimo = 0.0
    registro = CARPETA / "eventos.jsonl"
    enlace = Enlace()
    while True:
        f, t = lector.ultimo()
        if f is None or t == t_ultimo:
            time.sleep(periodo / 2)
            continue
        if t - t_ultimo < periodo:
            time.sleep(periodo - (t - t_ultimo))
            continue
        t_ultimo = t
        for ev in seg.procesar(f, t):
            sello = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            info = {"cuando": sello, "tipo": ev.tipo, "metidas": ev.metidas,
                    "movidas": sorted(ev.movidas), "aparecidas": ev.aparecidas,
                    "saque": ev.saque, "forzado": ev.forzado, "fase": seg.fase}
            if ev.tipo == "nueva_partida":
                enlace.partida_id = None
            if ev.tipo == "tiro":
                try:
                    info["app"] = registrar(ev, enlace)
                except (urllib.error.URLError, TimeoutError, ValueError) as e:
                    info["app"] = {"accion": "error", "detalle": str(e)}
            log.info("evento %s", json.dumps(info, ensure_ascii=False))
            with open(registro, "a") as fh:
                fh.write(json.dumps(info, ensure_ascii=False) + "\n")
            try:
                ficha(ev, CARPETA / f"{sello}_{ev.tipo}.jpg")
            except Exception:  # la ficha es solo depuración
                log.exception("no se pudo guardar la ficha")


if __name__ == "__main__":
    main()
