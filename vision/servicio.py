"""Servicio en directo: cámara → tiros → turnos en la app.

Lee el stream de MediaMTX, sigue la partida (tiros.py) y, por cada tiro, registra el
turno en la partida en curso de la app (POST /partidas/{id}/turnos), igual que el
formulario del frontend: jugador = siguiente_jugador_id, bola_en_mano de la partida, y
la app aplica sus reglas (blanca dentro, bola 8 ilegal, grupos, siguiente jugador...).
Además guarda en la app el vídeo y las posiciones de cada tiro.

Quien decide si se apuntan los turnos es la persona, con el interruptor «Automático» de la
app: el servicio manda un latido (POST /camara/latido) y la respuesta trae el ajuste. Con el
interruptor apagado sigue la partida y guarda los tiros igual, pero no apunta turnos.

Variables de entorno:
    VISION_FUENTE     rtsp://127.0.0.1:8554/mesa
    VISION_API        http://127.0.0.1:8020/api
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
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

import clips
from analizar_video import ficha
from banda import HZ as BANDA_HZ, Banda, Seguimiento
from bolas import caracteristicas, detectar_bolas
from contacto import Contacto, primer_contacto
from mesa import SALIDA_ALTO, SALIDA_ANCHO, Mesa
from rebotes import Entrada, bandas_blanca, entradas, hacia_donde
from tiros import MOVIDA_PX, OBS_HZ, Evento, SeguidorPartida, _es_blanca

FUENTE = os.environ.get("VISION_FUENTE", "rtsp://127.0.0.1:8554/mesa")
API = os.environ.get("VISION_API", "http://127.0.0.1:8020/api").rstrip("/")
CARPETA = Path(os.environ.get("VISION_EVENTOS", "/srv/billar/videos/eventos"))

GUARDA_S = 45.0          # vídeo reciente que se conserva (jpg en memoria, ~300 MB) para mirar
                         # a 30 fps qué bola tocó primero la blanca
CONTACTO_ANTES_S, CONTACTO_DESPUES_S = 0.5, 3.0
FALTA_OBJETIVO = "No toca objetivo legal"
FALTA_BANDA = "Falta de banda"
ENTRADA_MAX_S = 6.0      # tras el choque, lo que tarda como mucho en entrar una bola
HILOS_IMAGEN = 4
CORTE_S = 0.25           # sin fotogramas este tiempo en medio de un tiro, falta un trozo de vídeo
MOVIDA_MIN_PX = 3.0      # desplazamiento de una bola entre los dos estados que ya es haberla tocado
LATIDO_S = 2.0
SIN_SENAL_S = 5.0        # sin fotogramas nuevos este tiempo, la cámara no está emitiendo
APP_CAIDA_REINTENTOS, APP_CAIDA_ESPERA_S = 10, 3.0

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
        self.tam = (0, 0)     # ancho y alto del fotograma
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
            self.tam = (f.shape[1], f.shape[0])
        _, jpg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 85])
        with self._lock:
            self._recientes.append((t, jpg))
            while self._recientes[0][0] < t - GUARDA_S:
                self._recientes.popleft()

    @property
    def emitiendo(self) -> bool:
        return self.conectado and time.monotonic() - self._t < SIN_SENAL_S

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
    for quedan in reversed(range(APP_CAIDA_REINTENTOS)):
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.URLError as e:
            # App reiniciándose: no ha recibido nada, repetir no duplica el turno
            if not quedan or not isinstance(e.reason, ConnectionRefusedError):
                raise
            time.sleep(APP_CAIDA_ESPERA_S)


def partida_en_curso() -> dict | None:
    partidas = _api("GET", "/partidas")
    en_curso = [p for p in partidas if p.get("estado") == "en_curso"]
    if not en_curso:
        return None
    return max(en_curso, key=lambda p: p["fecha"])  # la más reciente


@dataclass
class Visto:
    """Un tiro de la cámara con lo que se sabe de él."""
    ev: Evento
    contacto: Contacto | None = None
    banda: Banda | None = None
    bandas_blanca: int | None = None  # antes de tocar bola
    entradas: dict[int, Entrada] = field(default_factory=dict)   # por dónde entró cada metida
    clip: Future | None = None        # mp4 codificándose en segundo plano
    antelacion: float = 0.0           # segundos del clip antes de arrancar la blanca
    duracion: float = 0.0


@dataclass
class Mando:
    """Lo que ha decidido la persona en la app."""
    automatico: bool = False
    desde: datetime | None = None     # los tiros anteriores al cambio eran cosa suya
    seguir: int | None = None         # partida ya empezada que hay que seguir

    def apunta(self, ev: Evento) -> bool:
        return self.automatico and (self.desde is None or _utc(ev.t_fin) >= self.desde)


def pedir_mando(emitiendo: bool, partida_id: int | None) -> Mando:
    r = _api("POST", "/camara/latido", {"emitiendo": emitiendo, "partida_id": partida_id})
    return Mando(r["automatico"], datetime.fromisoformat(r["desde"]) if r["desde"] else None, r["seguir"])


class Enlace:
    """Partida de la app que corresponde a la partida que se ve en la mesa.

    Se enlaza con el saque: a una partida creada antes y aún SIN turnos (así nunca se
    escriben tiros en una partida vieja que se quedó sin cerrar), o a una creada justo
    después de sacar (CREAR_TARDE_S, o SOLO_SAQUE_S si no se ha tirado más). Mientras tanto
    los tiros esperan en `cola`. También se enlaza cuando se pide en la app (`seguir`).
    """

    def __init__(self) -> None:
        self.mando = Mando()
        self.partida_id: int | None = None
        self.cola: list[Visto] = []
        self.vistos = 0           # tiros de esta partida ya tratados
        self.saque_utc: datetime | None = None
        self.nueve_dentro: float | None = None   # cuándo entró la 9, si fue en el último tiro

    def soltar(self) -> None:
        self.partida_id, self.cola, self.saque_utc, self.vistos = None, [], None, 0
        self.nueve_dentro = None


NUEVE_ESPERA_S = 600.0      # la app deja añadir una falta hasta 10 min después de acabar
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
    with ThreadPoolExecutor(HILOS_IMAGEN) as ex:
        fotogramas = list(ex.map(lambda x: mesa.rectificar(cv2.imdecode(x[1], cv2.IMREAD_COLOR)), tramo))
    return primer_contacto(fotogramas, [t for t, _ in tramo], ev.antes.bolas, _cambian(ev) - {0}, ev.t_inicio)


def _cambian(ev: Evento) -> set[int]:
    """Bolas que han entrado o se han movido, aunque sea un poco. El autoenfoque del móvil hace
    zoom y desplaza todas las quietas a la vez (hasta 5 px): eso se descuenta."""
    a, d = ev.antes.bolas, ev.despues.bolas
    nums = [n for n in a if n in d]
    p = np.array([a[n] for n in nums]).reshape(-1, 2)
    mov = np.array([d[n] for n in nums]).reshape(-1, 2) - p
    quietas = [i for i in range(len(nums)) if np.hypot(*mov[i]) <= MOVIDA_PX]
    comun = np.zeros_like(mov)
    while len(quietas) >= 4:
        # zoom y desplazamiento: mov = s * p + t, igual para todas
        A = np.vstack([np.column_stack([p[quietas][:, e], np.full(len(quietas), 1 - e), np.full(len(quietas), e)])
                       for e in (0, 1)])
        s, tx, ty = np.linalg.lstsq(A, mov[quietas].T.ravel(), rcond=None)[0]
        comun = s * p + (tx, ty)
        resto = np.hypot(*(mov - comun)[quietas].T)
        if resto.max() <= MOVIDA_MIN_PX:
            break
        quietas.pop(int(resto.argmax()))
    else:
        comun[:] = 0
    return set(ev.metidas) | {n for n, r in zip(nums, np.hypot(*(mov - comun).T)) if r > MOVIDA_MIN_PX}


def mirar_banda(ev: Evento, c: Contacto | None, tramo: list[tuple[float, np.ndarray]], mesa: Mesa) -> Banda | None:
    """¿Llegó alguna bola a banda tras el contacto? Solo importa si no entró ninguna. Se deja
    de mirar en cuanto una se acerca: casi todos los tiros se resuelven en el primer segundo."""
    if ev.saque or ev.metidas or ev.antes is None or ev.despues is None or not tramo or tramo[0][0] > ev.t_inicio:
        return None
    prox = c.t_contacto if c is not None and c.segura and c.t_contacto is not None else ev.t_inicio
    elegidos, tiempos = [], [prox]
    for t, jpg in tramo:
        if t >= prox:
            elegidos.append(jpg)
            tiempos.append(t)
            prox = max(prox + 1 / BANDA_HZ, t + 0.5 / BANDA_HZ)
    if len(elegidos) < 2 or np.diff(tiempos).max() > CORTE_S:
        return Banda(None)      # señal cortada: no se sabe qué pasó mientras tanto

    def bolas(jpg: np.ndarray) -> list[tuple[float, float]]:
        return _sitios(jpg, mesa)

    seg = Seguimiento()
    with ThreadPoolExecutor(HILOS_IMAGEN) as ex:
        for k in range(0, len(elegidos), 2 * HILOS_IMAGEN):
            for vistas in ex.map(bolas, elegidos[k:k + 2 * HILOS_IMAGEN]):
                seg.nuevo(vistas)
            if seg.llega_alguna():
                break
    a, d = ev.antes.bolas, ev.despues.bolas
    return seg.juzgar(a, {n: d[n] for n in _cambian(ev) | {0} if n in d})


def _sitios(jpg: np.ndarray, mesa: Mesa, con_blanca: bool = True) -> list[tuple[float, float]]:
    img = mesa.rectificar(cv2.imdecode(jpg, cv2.IMREAD_COLOR))
    bolas = detectar_bolas(img)
    if not con_blanca:
        for b in bolas:
            caracteristicas(img, b)
        bolas = [b for b in bolas if not _es_blanca(b)]
    return [(b.x, b.y) for b in bolas]


def mirar_entradas(ev: Evento, c: Contacto | None, tramo: list[tuple[float, np.ndarray]], mesa: Mesa) -> dict[int, Entrada]:
    """Tronera y bandas de cada bola metida. A la cadencia del vídeo: una bola rápida va y vuelve
    de la banda en un par de fotogramas."""
    if ev.saque or not set(ev.metidas) - {0} or ev.antes is None or c is None or c.t_contacto is None:
        return {}
    a = c.t_contacto - 0.1
    trozo = [(t, jpg) for t, jpg in tramo if a <= t <= a + ENTRADA_MAX_S]
    if len(trozo) < 5 or np.diff([t for t, _ in trozo]).max() > CORTE_S:
        return {}
    with ThreadPoolExecutor(HILOS_IMAGEN) as ex:
        vistas = list(ex.map(lambda x: _sitios(x[1], mesa, con_blanca=False), trozo))
    return entradas(vistas, ev.antes.bolas, ev.metidas, c.primera, hacia_donde(c, ev.antes.bolas))


def objetivo_ilegal(ev: Evento, c: Contacto | None, grupo: str | None, objetivo: int | None = None) -> bool:
    """¿Es seguro que la blanca no tocó primero una bola legal? Legal: mesa abierta,
    cualquiera menos la 8; con grupo, una propia, o la 8 si ya no quedan. En bola 9, la más
    baja: tienen que coincidir la mesa que se ve y la app (`objetivo`)."""
    if c is None or not c.segura:
        return False
    if ev.modalidad == "bola9":
        return c.primera is None or c.primera not in {objetivo, min(ev.antes.numeros - {0}, default=objetivo)}
    if 8 in ev.metidas:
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


def registrar(v: Visto, enlace: Enlace) -> dict:
    """Registra el tiro como turno. Devuelve un resumen de lo hecho (o lo que se haría)."""
    ev = v.ev
    if ev.saque:
        enlace.soltar()
        enlace.saque_utc = _utc(ev.t_fin)
    if enlace.partida_id is None and enlace.saque_utc is not None:
        enlace.cola.append(v)
        hecho = enlazar(enlace)
        if ev.acaba and enlace.partida_id is None:
            enlace.soltar()   # partida jugada sin la app: sus tiros no son de la siguiente
        return hecho
    p = partida_en_curso()
    if p is None:
        return {"accion": "ninguna", "motivo": "no hay partida en curso"}
    if enlace.partida_id != p["id"]:
        return {"accion": "ninguna", "motivo": f"la partida {p['id']} no empezó con un saque visto por la cámara"}
    return _anotar(p, v, enlace)


def enlazar(enlace: Enlace) -> dict:
    """Busca la partida de la app para el saque visto y le apunta los tiros en cola."""
    p = partida_en_curso()
    if p is None:
        return {"accion": "en cola", "motivo": "no hay partida en curso"}
    if p["modalidad"] != enlace.cola[0].ev.modalidad:
        # Se puede estar a tiempo de crear la buena: se espera como si no hubiera ninguna
        return {"accion": "en cola", "motivo": f"la partida {p['id']} es de {p['modalidad']} y no se ha montado así"}
    tras_saque = (datetime.fromisoformat(p["fecha"]) - enlace.saque_utc).total_seconds()
    if tras_saque > (SOLO_SAQUE_S if len(enlace.cola) == 1 else CREAR_TARDE_S):
        enlace.soltar()
        return {"accion": "ninguna", "motivo": f"la partida {p['id']} se creó mucho después del saque"}
    n = len(_api("GET", f"/partidas/{p['id']}/turnos"))
    auto = enlace.mando.automatico
    # Con turnos y anterior al saque suele ser una partida vieja sin cerrar, salvo que sea de
    # hace un momento y alguien haya apuntado a mano los tiros que se acaban de ver.
    a_mano = n <= len(enlace.cola) and tras_saque > -SOLO_SAQUE_S
    if n and tras_saque <= 0 and auto and not a_mano:
        return {"accion": "en cola", "motivo": f"la partida {p['id']} es anterior al saque y ya tiene {n} turnos"}
    enlace.partida_id = p["id"]
    # Los primeros n tiros ya los ha apuntado alguien a mano (sin automático, siempre).
    enlace.vistos = n if auto else 0
    for v in enlace.cola[:enlace.vistos]:
        guardar_tiro(p["id"], v)
    pendientes, enlace.cola = enlace.cola[enlace.vistos:], []
    hechos = []
    for v in pendientes:
        hechos.append(_anotar(p, v, enlace))
        if auto:
            p = partida_en_curso()   # el turno cambia jugador y bola en mano
            if p is None or p["id"] != enlace.partida_id:
                break
    return hechos[0] if len(hechos) == 1 else {"accion": "enlazada", "partida": enlace.partida_id, "turnos": hechos}


def seguir(enlace: Enlace) -> str | None:
    """Engancha con la partida ya empezada que se ha pedido en la app, desde este momento.
    Devuelve a qué se juega, o None si no hay nada que enganchar."""
    p = partida_en_curso()
    if p is None or p["id"] != enlace.mando.seguir or p["id"] == enlace.partida_id:
        return None
    for v in enlace.cola:      # vistos sin saber de qué partida eran, y ya apuntados a mano
        guardar_tiro(p["id"], v)
    enlace.soltar()
    enlace.partida_id = p["id"]
    enlace.vistos = len(_api("GET", f"/partidas/{p['id']}/turnos"))
    log.info("siguiendo la partida %s, pedido en la app", p["id"])
    return p["modalidad"]


def vuelve_la_nueve(enlace: Enlace) -> bool:
    """Tras meter la 9: ¿sigue la partida, con el tiro ya apuntado? Entonces hubo falta (la
    vea la cámara o la añada alguien después) y la 9 vuelve a la mesa."""
    if enlace.nueve_dentro is None or enlace.partida_id is None:
        return False
    if time.monotonic() - enlace.nueve_dentro > NUEVE_ESPERA_S:
        enlace.nueve_dentro = None
        return False
    try:
        if _api("GET", f"/partidas/{enlace.partida_id}")["estado"] != "en_curso":
            return False
        if len(_api("GET", f"/partidas/{enlace.partida_id}/turnos")) < enlace.vistos:
            return False     # se apunta a mano y aún no lo han hecho
    except urllib.error.HTTPError:
        enlace.nueve_dentro = None      # la han borrado
        return False
    enlace.nueve_dentro = None
    return True


def _faltas_vistas(p: dict, v: Visto, jugador: int) -> list[int]:
    """Faltas seguras que ha visto la cámara. Si no toca bola legal, la banda da igual."""
    objetivo = None
    if v.ev.modalidad == "bola9" and v.contacto is not None:
        objetivo = _api("GET", f"/partidas/{p['id']}/estado")["bola_objetivo"]
    if objetivo_ilegal(v.ev, v.contacto, _grupo(p, jugador), objetivo):
        falta = _falta_id(FALTA_OBJETIVO)
    elif v.banda is not None and v.banda.llega is False:
        falta = _falta_id(FALTA_BANDA)
    else:
        return []
    return [falta] if falta else []


def _anotar(p: dict, v: Visto, enlace: Enlace) -> dict:
    ev = v.ev
    if p.get("bola_en_mano") and ev.recolocada:
        return {"accion": "ninguna", "motivo": "bola en mano: están colocando la blanca"}
    jugador = p["siguiente_jugador_id"]
    apunta = enlace.mando.apunta(ev)
    if not apunta:
        # La persona apunta a mano, a menudo antes que la cámara: el jugador de
        # este tiro es el del turno ya apuntado.
        turnos = _api("GET", f"/partidas/{p['id']}/turnos")
        if len(turnos) > enlace.vistos:
            jugador = sorted(turnos, key=lambda t: t["numero"])[enlace.vistos]["jugador_id"]
    enlace.vistos += 1
    enlace.nueve_dentro = time.monotonic() if ev.modalidad == "bola9" and 9 in ev.metidas else None
    faltas = _faltas_vistas(p, v, jugador)
    datos = {
        "jugador_id": jugador,
        "bolas_metidas": ev.metidas,
        "falta_id": faltas[0] if faltas else None,
        "falta_ids": faltas,
        "bola_en_mano": bool(p.get("bola_en_mano")),
        "camara": True,     # la app avisa en los móviles
    }
    if not apunta:
        guardar_tiro(p["id"], v)
        return {"accion": "sin apuntar", "partida": p["id"], "turno": datos}
    try:
        r = _api("POST", f"/partidas/{p['id']}/turnos", datos)
    except urllib.error.HTTPError as e:
        if e.code != 409:
            raise
        # Alguien ha apuntado este mismo tiro a mano entretanto: se guarda el vídeo y ya está
        guardar_tiro(p["id"], v)
        return {"accion": "ya apuntado", "partida": p["id"], "turno": datos}
    guardar_tiro(p["id"], v, r.get("id"))
    return {"accion": "registrado", "partida": p["id"], "turno": datos, "respuesta": {
        k: r.get(k) for k in ("numero", "repite", "partida_finalizada", "siguiente_jugador_id")}}


# ── Vídeo del tiro ────────────────────────────────────────────────────────────
# Un solo hilo: codificar (~3 s) no retrasa los turnos, y la subida de un tiro siempre
# va detrás de su codificación.
_video = ThreadPoolExecutor(1, thread_name_prefix="video")


def _posiciones(estado) -> dict:
    """{bola: [x, y]} en fracción del ancho y el largo del tapete."""
    if estado is None:
        return {}
    return {int(n): [round(float(x) / SALIDA_ANCHO, 4), round(float(y) / SALIDA_ALTO, 4)]
            for n, (x, y) in estado.bolas.items()}


def datos_tiro(v: Visto, inicio: datetime, turno_id: int | None = None) -> dict:
    c = v.contacto
    return {
        "inicio": inicio.isoformat(), "duracion": round(v.duracion, 2), "antelacion": round(v.antelacion, 2),
        "turno_id": turno_id, "saque": bool(v.ev.saque), "metidas": [int(n) for n in v.ev.metidas],
        "toca": int(c.primera) if c and c.primera is not None else None, "toca_segura": bool(c and c.segura),
        "bandas_blanca": v.bandas_blanca,
        "entradas": {int(n): [e.bandas, e.tronera] for n, e in v.entradas.items()},
        "antes": _posiciones(v.ev.antes), "despues": _posiciones(v.ev.despues),
    }


def guardar_tiro(partida_id: int, v: Visto, turno_id: int | None = None) -> None:
    """Guarda en la app el tiro y su vídeo. Es un extra: si falla, el turno sigue apuntado."""
    datos = datos_tiro(v, _utc(v.ev.t_inicio), turno_id)
    _video.submit(_subir, partida_id, datos, v.clip)


def _subir(partida_id: int, datos: dict, clip: Future | None) -> None:
    try:
        tiro = _api("POST", f"/partidas/{partida_id}/tiros", datos)
        mp4 = clip.result() if clip is not None else None
        if mp4:
            subir_clip(tiro["id"], mp4)
    except Exception:
        log.exception("tiro sin vídeo en la app")


def subir_clip(tiro_id: int, mp4: bytes) -> None:
    req = urllib.request.Request(f"{API}/tiros/{tiro_id}/clip", method="PUT", data=mp4,
                                 headers={"Content-Type": "video/mp4"})
    urllib.request.urlopen(req, timeout=20).close()


class Registrador(threading.Thread):
    """Trata los eventos en orden y en su propio hilo: mirar el contacto (~1-3 s) y hablar
    con la app no pueden parar el seguimiento de la mesa."""

    def __init__(self, lector: LectorUltimo, seguidor: SeguidorPartida):
        super().__init__(daemon=True)
        self.lector, self.seguidor = lector, seguidor
        self.enlace = Enlace()
        self.cola: queue.Queue = queue.Queue()

    def nuevo(self, ev: Evento, fase: str, mesa: Mesa | None) -> None:
        # El vídeo se coge ya: si la cola va atrasada, no caduca
        tramo = (self.lector.tramo(ev.t_inicio - clips.ANTES_S, ev.t_fin + clips.DESPUES_S)
                 if ev.tipo == "tiro" else [])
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

    def latido(self) -> None:
        """Avisa a la app de que la cámara sigue viva y recoge lo que manda la persona."""
        antes = self.enlace.mando
        self.enlace.mando = pedir_mando(self.lector.emitiendo, self.enlace.partida_id)
        if self.enlace.mando.automatico != antes.automatico:
            log.info("automático %s", "encendido" if self.enlace.mando.automatico else "apagado")

    def latir(self) -> None:
        caida = False
        while True:
            try:
                self.latido()
                caida = False
            except (OSError, ValueError, KeyError) as e:   # manda lo último que se supo
                if not caida:
                    log.warning("sin respuesta de la app: %s", e)
                caida = True
            time.sleep(LATIDO_S)

    def _sondear(self) -> None:
        """Con la mesa parada: ¿hay que seguir otra partida?, ¿existe ya la del saque visto?"""
        try:
            self._seguir()
            if vuelve_la_nueve(self.enlace):
                self.seguidor.sigue()
            if not self.enlace.cola:
                return
            hecho = enlazar(self.enlace)
            if hecho["accion"] != "en cola":
                log.info("enlace %s", json.dumps(hecho, ensure_ascii=False))
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            log.warning("app no disponible: %s", e)

    def _seguir(self) -> None:
        if self.enlace.mando.seguir is not None and (modalidad := seguir(self.enlace)):
            self.seguidor.jugar_a(modalidad)

    def _visto(self, ev: Evento, contacto: Contacto | None, banda: Banda | None, tramo: list,
               mesa: Mesa | None) -> Visto:
        v = Visto(ev, contacto, banda)
        de_partida = ev.saque or self.enlace.partida_id is not None or self.enlace.saque_utc is not None
        if len(tramo) > 1 and mesa is not None and de_partida:   # el peloteo no se guarda
            v.antelacion, v.duracion = ev.t_inicio - tramo[0][0], tramo[-1][0] - tramo[0][0]
            v.clip = _video.submit(clips.clip, tramo, mesa, self.lector.tam)
        return v

    def _tratar(self, ev: Evento, fase: str, mesa: Mesa | None, tramo: list) -> None:
        sello = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        info = {"cuando": sello, "inicio": f"{_utc(ev.t_inicio):%H:%M:%S}",
                "fin": f"{_utc(ev.t_fin):%H:%M:%S}", "tipo": ev.tipo, "metidas": ev.metidas,
                "movidas": sorted(ev.movidas), "aparecidas": ev.aparecidas,
                "modalidad": ev.modalidad, "saque": ev.saque, "forzado": ev.forzado, "fase": fase}
        if ev.tipo == "nueva_partida":
            self.enlace.soltar()
        if ev.tipo == "tiro":
            contacto = banda = None
            cerca = [x for x in tramo if ev.t_inicio - CONTACTO_ANTES_S <= x[0] <= ev.t_inicio + CONTACTO_DESPUES_S]
            try:
                if mesa is not None:
                    contacto = mirar_contacto(ev, cerca, mesa)
                    banda = mirar_banda(ev, contacto, tramo, mesa)
            except Exception:   # el tiro se registra igual, solo sin esas faltas
                log.exception("no se pudo mirar el contacto o la banda")
            blanca, entran = None, {}
            try:     # aparte: es un extra, y las faltas ya están
                if mesa is not None:
                    blanca = bandas_blanca(contacto, ev.antes.bolas) if ev.antes else None
                    entran = mirar_entradas(ev, contacto, tramo, mesa)
            except Exception:
                log.exception("no se pudieron mirar los rebotes")
            info["rebotes"] = {"blanca": blanca, "entradas": {n: [e.bandas, e.tronera] for n, e in entran.items()}}
            if contacto is not None:
                info["toca"] = {"primera": contacto.primera, "segura": bool(contacto.segura)}
            if banda is not None:
                info["banda"] = {"llega": banda.llega, "cerca": banda.cerca}
            try:
                self.latido()     # el interruptor puede haber cambiado hace un instante
                self._seguir()
                v = self._visto(ev, contacto, banda, tramo, mesa)
                v.bandas_blanca, v.entradas = blanca, entran
                info["app"] = registrar(v, self.enlace)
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
    log.info("fuente %s · api %s", FUENTE, API)
    lector = LectorUltimo(FUENTE)
    seg = SeguidorPartida(guardar_miniaturas=True)
    registrador = Registrador(lector, seg)
    registrador.start()
    threading.Thread(target=registrador.latir, daemon=True).start()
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
