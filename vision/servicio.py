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
import queue
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2

import numpy as np

from analizar_video import ficha
from contacto import Contacto, primer_contacto
from mesa import Mesa
from tiros import OBS_HZ, Evento, SeguidorPartida

FUENTE = os.environ.get("VISION_FUENTE", "rtsp://127.0.0.1:8554/mesa")
API = os.environ.get("VISION_API", "http://127.0.0.1:8020/api").rstrip("/")
REGISTRAR = os.environ.get("VISION_REGISTRAR", "0") == "1"
CARPETA = Path(os.environ.get("VISION_EVENTOS", "/srv/billar/videos/eventos"))

GUARDA_S = 45.0          # vídeo reciente que se conserva (jpg en memoria, ~300 MB) para mirar
                         # a 30 fps qué bola tocó primero la blanca
CONTACTO_ANTES_S, CONTACTO_DESPUES_S = 0.5, 3.0
FALTA_OBJETIVO = "No toca objetivo legal"

log = logging.getLogger("vision")


class LectorUltimo:
    """Lee el stream en un hilo y se queda solo con el último fotograma (sin retraso
    acumulado si el análisis va más lento que el vídeo). Reconecta solo. Además guarda
    comprimidos los últimos GUARDA_S segundos."""

    def __init__(self, fuente: str):
        self.fuente = fuente
        self._fot = None
        self._t = 0.0
        self._recientes: deque[tuple[float, np.ndarray]] = deque()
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
                self._guardar(f)
            cap.release()
            self.conectado = False
            log.warning("stream perdido; reintento en 5 s")
            time.sleep(5)

    def _guardar(self, f: np.ndarray) -> None:
        t = time.monotonic()
        with self._lock:
            self._fot, self._t = f, t
        _, jpg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 85])
        with self._lock:
            self._recientes.append((t, jpg))
            while self._recientes[0][0] < t - GUARDA_S:
                self._recientes.popleft()

    def ultimo(self):
        with self._lock:
            return self._fot, self._t

    def tramo(self, a: float, b: float) -> list[tuple[float, np.ndarray]]:
        """Fotogramas comprimidos entre dos instantes."""
        with self._lock:
            return [(t, j) for t, j in self._recientes if a <= t <= b]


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

    Se enlaza con el saque: a una partida creada antes y aún SIN turnos (así nunca se
    escriben tiros en una partida vieja que se quedó sin cerrar), o a una creada justo
    después de sacar (CREAR_TARDE_S, o SOLO_SAQUE_S si no se ha tirado más). Mientras tanto los tiros esperan en `cola`.
    """

    def __init__(self) -> None:
        self.partida_id: int | None = None
        self.cola: list[tuple[Evento, Contacto | None]] = []
        self.vistos = 0           # tiros de esta partida ya tratados
        self.saque_utc: datetime | None = None

    def soltar(self) -> None:
        self.partida_id, self.cola, self.saque_utc, self.vistos = None, [], None, 0


CREAR_TARDE_S = 120.0       # margen para crear la partida en la app después de sacar
SOLO_SAQUE_S = 15 * 60.0    # ídem si aún no se ha tirado nada más que el saque


def _utc(t: float) -> datetime:
    """Instante del vídeo (reloj monotónico del lector) a hora UTC sin zona, como la app."""
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=time.monotonic() - t)


def mirar_contacto(ev: Evento, tramo: list[tuple[float, np.ndarray]], mesa: Mesa) -> Contacto | None:
    """Primera bola que tocó la blanca en ese tiro (None si falta vídeo o es el saque)."""
    if ev.saque or ev.antes is None or ev.despues is None or len(tramo) < 30:
        return None
    if tramo[0][0] > ev.t_inicio:
        return None
    with ThreadPoolExecutor(4) as ex:
        fotogramas = list(ex.map(lambda x: mesa.rectificar(cv2.imdecode(x[1], cv2.IMREAD_COLOR)), tramo))
    a, d = ev.antes.bolas, ev.despues.bolas
    cambian = (set(ev.metidas) | {n for n in a if n in d and np.hypot(*np.subtract(a[n], d[n])) > 3}) - {0}
    return primer_contacto(fotogramas, [t for t, _ in tramo], a, cambian, ev.t_inicio)


def objetivo_ilegal(ev: Evento, c: Contacto | None, grupo: str | None) -> bool:
    """¿Es seguro que la blanca no tocó primero una bola legal? Legal: mesa abierta,
    cualquiera menos la 8; con grupo, una propia, o la 8 si ya no quedan."""
    if c is None or not c.segura or 8 in ev.metidas:
        return False
    if c.primera is None:
        return True
    en_mesa = ev.antes.numeros - {0, 8}
    if grupo is None:
        return c.primera == 8 and bool(en_mesa)
    propias = {n for n in en_mesa if (n < 8) == (grupo == "lisas")}
    return c.primera not in (propias or {8})


def _grupo(p: dict, jugador_id: int) -> str | None:
    return p.get("equipo1_grupo") if jugador_id in p.get("equipo1_jugadores", []) else p.get("equipo2_grupo")


_faltas: dict[str, int] = {}


def _falta_id(nombre: str) -> int | None:
    if not _faltas:
        _faltas.update({f["nombre"]: f["id"] for f in _api("GET", "/faltas")})
    return _faltas.get(nombre)


def registrar(ev: Evento, enlace: Enlace, contacto: Contacto | None = None) -> dict:
    """Registra el tiro como turno. Devuelve un resumen de lo hecho (o lo que se haría)."""
    if ev.saque:
        enlace.soltar()
        enlace.saque_utc = _utc(ev.t_fin)
    if enlace.partida_id is None and enlace.saque_utc is not None:
        enlace.cola.append((ev, contacto))
        hecho = enlazar(enlace)
        if 8 in ev.metidas and enlace.partida_id is None:
            enlace.soltar()   # partida jugada sin la app: sus tiros no son de la siguiente
        return hecho
    p = partida_en_curso()
    if p is None:
        return {"accion": "ninguna", "motivo": "no hay partida en curso"}
    if enlace.partida_id != p["id"]:
        return {"accion": "ninguna", "motivo": f"la partida {p['id']} no empezó con un saque visto por la cámara"}
    return _anotar(p, ev, contacto, enlace)


def enlazar(enlace: Enlace) -> dict:
    """Busca la partida de la app para el saque visto y le apunta los tiros en cola."""
    p = partida_en_curso()
    if p is None:
        return {"accion": "en cola", "motivo": "no hay partida en curso"}
    if p.get("modalidad", "bola8") != "bola8":
        enlace.soltar()
        return {"accion": "ninguna", "motivo": f"la partida {p['id']} no es de bola 8"}
    tras_saque = (datetime.fromisoformat(p["fecha"]) - enlace.saque_utc).total_seconds()
    if tras_saque > (SOLO_SAQUE_S if len(enlace.cola) == 1 else CREAR_TARDE_S):
        enlace.soltar()
        return {"accion": "ninguna", "motivo": f"la partida {p['id']} se creó mucho después del saque"}
    n = len(_api("GET", f"/partidas/{p['id']}/turnos"))
    if n and tras_saque <= 0 and REGISTRAR:
        return {"accion": "en cola", "motivo": f"la partida {p['id']} es anterior al saque y ya tiene {n} turnos"}
    enlace.partida_id = p["id"]
    # Los primeros n tiros ya los ha apuntado alguien a mano (en sombra, siempre).
    enlace.vistos = n if REGISTRAR else 0
    pendientes, enlace.cola = enlace.cola[enlace.vistos:], []
    hechos = []
    for ev, contacto in pendientes:
        hechos.append(_anotar(p, ev, contacto, enlace))
        if REGISTRAR:
            p = partida_en_curso()   # el turno cambia jugador y bola en mano
            if p is None or p["id"] != enlace.partida_id:
                break
    return hechos[0] if len(hechos) == 1 else {"accion": "enlazada", "partida": enlace.partida_id, "turnos": hechos}


def _anotar(p: dict, ev: Evento, contacto: Contacto | None, enlace: Enlace) -> dict:
    jugador = p["siguiente_jugador_id"]
    if not REGISTRAR:
        # En sombra la persona apunta a mano, a menudo antes que la cámara: el jugador de
        # este tiro es el del turno ya apuntado.
        turnos = _api("GET", f"/partidas/{p['id']}/turnos")
        if len(turnos) > enlace.vistos:
            jugador = sorted(turnos, key=lambda t: t["numero"])[enlace.vistos]["jugador_id"]
    enlace.vistos += 1
    falta = _falta_id(FALTA_OBJETIVO) if objetivo_ilegal(ev, contacto, _grupo(p, jugador)) else None
    datos = {
        "jugador_id": jugador,
        "bolas_metidas": ev.metidas,
        "falta_id": falta,
        "falta_ids": [falta] if falta else [],
        "bola_en_mano": bool(p.get("bola_en_mano")),
    }
    if not REGISTRAR:
        return {"accion": "sombra", "partida": p["id"], "turno": datos}
    r = _api("POST", f"/partidas/{p['id']}/turnos", datos)
    return {"accion": "registrado", "partida": p["id"], "turno": datos, "respuesta": {
        k: r.get(k) for k in ("numero", "repite", "partida_finalizada", "siguiente_jugador_id")}}


class Registrador(threading.Thread):
    """Trata los eventos en orden y en su propio hilo: mirar el contacto (~1-3 s) y hablar
    con la app no pueden parar el seguimiento de la mesa."""

    def __init__(self, lector: LectorUltimo):
        super().__init__(daemon=True)
        self.lector = lector
        self.enlace = Enlace()
        self.cola: queue.Queue = queue.Queue()

    def nuevo(self, ev: Evento, fase: str, mesa: Mesa | None) -> None:
        # El vídeo se coge ya: si la cola va atrasada, no caduca
        tramo = (self.lector.tramo(ev.t_inicio - CONTACTO_ANTES_S, min(ev.t_inicio + CONTACTO_DESPUES_S, ev.t_fin))
                 if ev.tipo == "tiro" and not ev.saque else [])
        self.cola.put((ev, fase, mesa, tramo))

    def run(self) -> None:
        while True:
            try:
                tarea = self.cola.get(timeout=3.0)
            except queue.Empty:
                self._sondear()
                continue
            try:
                self._tratar(*tarea)
            except Exception:
                log.exception("evento sin registrar")

    def _sondear(self) -> None:
        """Saque visto y partida aún sin crear en la app: mirar si ya existe."""
        if not self.enlace.cola:
            return
        try:
            hecho = enlazar(self.enlace)
            if hecho["accion"] != "en cola":
                log.info("enlace %s", json.dumps(hecho, ensure_ascii=False))
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            log.warning("app no disponible: %s", e)

    def _tratar(self, ev: Evento, fase: str, mesa: Mesa | None, tramo: list) -> None:
        sello = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        info = {"cuando": sello, "inicio": f"{_utc(ev.t_inicio):%H:%M:%S}",
                "fin": f"{_utc(ev.t_fin):%H:%M:%S}", "tipo": ev.tipo, "metidas": ev.metidas,
                "movidas": sorted(ev.movidas), "aparecidas": ev.aparecidas,
                "saque": ev.saque, "forzado": ev.forzado, "fase": fase}
        if ev.tipo == "nueva_partida":
            self.enlace.soltar()
        if ev.tipo == "tiro":
            contacto = None
            try:
                contacto = mirar_contacto(ev, tramo, mesa) if mesa is not None else None
            except Exception:   # sin contacto el tiro se registra igual, solo sin esa falta
                log.exception("no se pudo mirar el contacto")
            if contacto is not None:
                info["toca"] = {"primera": contacto.primera, "segura": bool(contacto.segura)}
            try:
                info["app"] = registrar(ev, self.enlace, contacto)
            except (urllib.error.URLError, TimeoutError, ValueError) as e:
                info["app"] = {"accion": "error", "detalle": str(e)}
        log.info("evento %s", json.dumps(info, ensure_ascii=False))
        with open(CARPETA / "eventos.jsonl", "a") as fh:
            fh.write(json.dumps(info, ensure_ascii=False) + "\n")
        try:
            ficha(ev, CARPETA / f"{sello}_{ev.tipo}.jpg")
        except Exception:  # la ficha es solo depuración
            log.exception("no se pudo guardar la ficha")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    CARPETA.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(2)   # con los 16 del server tarda lo mismo y gasta 2,5 veces más CPU
    log.info("modo %s · fuente %s · api %s", "REGISTRO" if REGISTRAR else "SOMBRA", FUENTE, API)
    lector = LectorUltimo(FUENTE)
    seg = SeguidorPartida(guardar_miniaturas=True)
    registrador = Registrador(lector)
    registrador.start()
    periodo = 1.0 / OBS_HZ
    t_ultimo = 0.0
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
            registrador.nuevo(ev, seg.fase, seg.calibrador.mesa)


if __name__ == "__main__":
    main()
