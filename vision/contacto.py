"""Qué bola toca primero la blanca y si algo llega a banda, a la cadencia del vídeo.

El seguidor (tiros.py) trabaja a 5 Hz con estados en reposo: sabe qué bolas se movieron,
no en qué orden. Aquí se miran todos los fotogramas del tiro (30 fps), ya rectificados:

- Cada bola tiene un recorte de referencia de antes del tiro. En cada fotograma se busca
  ese recorte alrededor de su sitio (correlación normalizada: aguanta sombras). El primer
  fotograma en que ya no está en su sitio es cuando se mueve.
- La primera bola que se mueve tras arrancar la blanca es la tocada. Si dos se mueven
  casi a la vez (racimo) decide la geometría: la que antes corta la trayectoria de la
  blanca. Si tampoco hay margen, `segura` = False.
- Solo cuenta si la blanca, seguida fotograma a fotograma, ha llegado hasta ella.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from bolas import AGUJEROS, COJIN, RADIO
from mesa import SALIDA_ALTO, SALIDA_ANCHO

LADO = int(RADIO * 1.1)      # semilado del recorte de una bola
BUSCA = 14                   # px que se busca alrededor de su sitio
MOVIDA_CONTACTO_PX = 2.5     # desplazamiento que ya es haberse movido
CORR_MIN = 0.55              # por debajo, en su sitio ya no está esa bola
CORR_VUELTA = 0.85       # la misma bola en su sitio (otra que pasa por allí da ~0,6)
SALIDA_MAX_S = 1.0       # la blanca arranca como mucho esto después del inicio del tiro
VEL_MAX_PX = 260         # px por fotograma a 30 fps (~11 m/s), un saque muy fuerte
ROCE_PX = 4.0
LENTA_PX = 40            # px por fotograma: por debajo puede ir mucho más rápido en el siguiente
ALCANCE_PX = RADIO * 2 * 1.4   # a esta distancia o menos, la blanca pudo tocar la bola
EMPATE_FOT = 1               # fotogramas de diferencia que se consideran empate


@dataclass
class Contacto:
    primera: int | None                  # número de la primera bola tocada (None: ninguna)
    segura: bool = True
    t_salida: float | None = None        # arranca la blanca
    t_contacto: float | None = None
    orden: list[tuple[int, float]] = field(default_factory=list)   # bola, segundos tras la salida
    pista: dict[int, np.ndarray] = field(default_factory=dict, repr=False)   # fotograma → sitio de la blanca
    i_contacto: int = 0                  # fotograma del choque


def _recorte(img: np.ndarray, x: float, y: float, m: int) -> np.ndarray:
    return cv2.getRectSubPix(img, (2 * m + 1, 2 * m + 1), (float(x), float(y)))


def _desplazamiento(img: np.ndarray, ref: np.ndarray, x: float, y: float) -> tuple[float, float, float]:
    """(dx, dy, correlación) del recorte `ref` buscado alrededor de (x, y)."""
    m = ref.shape[0] // 2
    c = cv2.matchTemplate(_recorte(img, x, y, m + BUSCA), ref, cv2.TM_CCOEFF_NORMED)
    _, mejor, _, (px, py) = cv2.minMaxLoc(c)
    return px - BUSCA, py - BUSCA, float(mejor)


def _temblor(fotogramas: list[np.ndarray], n_ref: int) -> np.ndarray:
    """Matriz afín 2x3 por fotograma con lo que se desplaza cada punto de la imagen aunque
    en la mesa no se mueva nada: el autoenfoque del móvil hace un pequeño zoom (±5 px en
    los extremos) y a veces vibra. Se ajusta con las 6 troneras."""
    refs = [np.median([_recorte(f, x, y, 40) for f in fotogramas[:n_ref]], axis=0).astype(np.uint8)
            for x, y in AGUJEROS]
    res = np.zeros((len(fotogramas), 2, 3))
    base = np.column_stack([AGUJEROS, np.ones(len(AGUJEROS))])
    for i, f in enumerate(fotogramas):
        d = np.array([_desplazamiento(f, r, x, y) for r, (x, y) in zip(refs, AGUJEROS)])
        ok = d[:, 2] >= 0.8
        if ok.sum() >= 4:
            res[i] = np.linalg.lstsq(base[ok], d[ok, :2], rcond=None)[0].T
    return res


def primer_contacto(fotogramas: list[np.ndarray], tiempos: list[float],
                    antes: dict[int, tuple[float, float]], cambian: set[int],
                    t_inicio: float, n_ref: int = 5) -> Contacto:
    """`fotogramas` rectificados desde un poco antes del tiro; `antes`: posiciones en el
    estado previo; `t_inicio`: inicio del tiro según el seguidor; `cambian`: bolas que acabaron moviéndose o metidas (solo esas cuentan:
    a las demás las pudo tapar un brazo un instante)."""
    if 0 not in antes:
        return Contacto(None, segura=False)
    refs = {n: np.median([_recorte(f, *antes[n], LADO) for f in fotogramas[:n_ref]], axis=0).astype(np.uint8)
            for n in (cambian | {0}) if n in antes}
    temblor = _temblor(fotogramas, n_ref)
    medidas = {n: np.array([_desplazamiento(f, r, *antes[n]) for f in fotogramas]) for n, r in refs.items()}
    fuera = {n: (np.hypot(*(m[:, :2] - temblor @ np.array([*antes[n], 1.0])).T) > MOVIDA_CONTACTO_PX) | (m[:, 2] < CORR_MIN)
             for n, m in medidas.items()}

    # La blanca: último fotograma en su sitio cerca del inicio del tiro. Ni el primero en que
    # falta (el taco la tapa mientras se apunta) ni el último de todos (puede volver a pasar).
    en_sitio = [i for i in np.nonzero(~fuera[0])[0] if tiempos[i] <= t_inicio + SALIDA_MAX_S]
    # Bien vista: el taco, al pasar por el sitio ya vacío, se le parece algo
    en_sitio = [i for i in en_sitio if medidas[0][i, 2] >= CORR_VUELTA] or en_sitio
    if not en_sitio or en_sitio[-1] >= len(fotogramas) - 2:
        return Contacto(None, segura=False)
    i0 = int(en_sitio[-1]) + 1

    def salida(n: int) -> int | None:
        """Fotograma en que la bola deja su sitio para no volver. Si más tarde se la ve
        otra vez allí, bien vista y un rato, es que solo la tapaba algo."""
        f, corr = fuera[n], medidas[n][:, 2]
        vuelta = ~f & (corr >= CORR_VUELTA)
        i = max(0, i0 - 1)
        while i < len(f) - 2:
            if f[i:i + 3].all():
                sigue = [k for k in range(i + 3, len(f) - 5) if vuelta[k:k + 5].all()]
                if not sigue:
                    return i
                i = sigue[-1] + 5
            else:
                i += 1
        return None

    orden = sorted((i, n) for n in refs if n != 0 and (i := salida(n)) is not None)
    c = Contacto(None, t_salida=tiempos[i0], orden=[(n, round(tiempos[i] - tiempos[i0], 2)) for i, n in orden])
    pista = _seguir_blanca(fotogramas, antes[0], i0, orden[-1][0] + 2 if orden else len(fotogramas))
    todas = [(i, n, _llega(pista, antes[n], i)) for i, n in orden]
    posibles = [(i, n, d) for i, n, d in todas if d is None or d <= ALCANCE_PX]
    if not posibles:
        # Si algo se movió sin la blanca cerca, no se sabe. Y si no se movió nada, solo es
        # seguro que no tocó nada si no pasó rozando ninguna bola.
        c.segura = not orden and not cambian and not _roza(pista, antes, cambian, len(fotogramas))
        return c
    i1, c.primera, d1 = posibles[0]
    # Con la blanca emborronada vale si es la única que se mueve en ese momento
    c.t_contacto, c.pista, c.i_contacto = tiempos[i1], pista, i1
    c.segura = d1 is not None or all(i - i1 > 3 for i, n, _ in posibles[1:])
    empatadas = [n for i, n, _ in posibles if i - i1 <= EMPATE_FOT]
    if len(empatadas) > 1:
        c.primera, c.segura = _por_geometria(pista, antes, empatadas, i1)
    # Una bola que se movió antes y se descartó por lejos deja en duda cuál fue la primera
    if _roza(pista, antes, cambian, i1) or any(i < i1 for i, _, d in todas if d is not None and d > ALCANCE_PX):
        c.segura = False
    return c


def _roza(pista: dict[int, np.ndarray], antes: dict[int, tuple[float, float]], cambian: set[int], i: int) -> bool:
    """¿Pasó la blanca, antes del fotograma i, pegada a una bola que no consta que se moviera?
    Un toque muy fino la desplaza menos de lo que se puede medir."""
    ks = sorted(k for k in pista if k < i)
    for n, b in antes.items():
        if n == 0 or n in cambian:
            continue
        for a, z in zip(ks, ks[1:]):
            if z - a <= 2 and _dist_tramo(pista[a], pista[z], np.array(b, float)) <= 2 * RADIO + ROCE_PX:
                return True
    return False


def _dist_tramo(a: np.ndarray, z: np.ndarray, b: np.ndarray) -> float:
    u = z - a
    t = float(np.clip((b - a) @ u / max(1e-6, float(u @ u)), 0, 1))
    return float(np.hypot(*(a + u * t - b)))


def _seguir_blanca(fotogramas, p0, i0: int, i_fin: int) -> dict[int, np.ndarray]:
    """Centro de la blanca por fotograma desde que arranca (los que no se ve, faltan)."""
    pista = {i0 - 2: np.array(p0, float), i0 - 1: np.array(p0, float)}
    v, ultimo = None, i0 - 1
    for i in range(i0, min(i_fin + 1, len(fotogramas))):
        dt = i - ultimo
        espera = _rebote(pista[ultimo] + (v * dt if v is not None else 0))
        lenta = v is None or np.hypot(*v) < LENTA_PX     # el primer paso visto es corto si el golpe cae a mitad de fotograma
        radio = 450.0 if lenta else 60 + 0.7 * float(np.hypot(*v)) * dt
        q = _blanca_en(fotogramas[i], tuple(espera), radio)
        if q is None:
            continue
        pista[i] = np.array(q)
        v, ultimo = (pista[i] - pista[ultimo]) / dt, i
    return pista


def _rebote(p: np.ndarray) -> np.ndarray:
    """Posición prevista fuera del lecho -> reflejada en la banda."""
    res = p.copy()
    for eje, largo in ((0, SALIDA_ANCHO), (1, SALIDA_ALTO)):
        a, b = COJIN + RADIO, largo - COJIN - RADIO
        if res[eje] < a:
            res[eje] = 2 * a - res[eje]
        elif res[eje] > b:
            res[eje] = 2 * b - res[eje]
    return res


def _llega(pista: dict[int, np.ndarray], bola: tuple[float, float], i: int) -> float | None:
    """Distancia mínima entre la bola (en su sitio) y el recorrido de la blanca justo antes
    de que la bola se mueva en el fotograma i. None si entonces no se veía (va tan rápida
    que sale emborronada) pero le daba tiempo a llegar."""
    b = np.array(bola, float)
    ultimo = max(k for k in pista if k < i)
    ks = [k for k in pista if i - 5 <= k <= i] or [ultimo]
    tramo = [pista[k] for k in sorted(ks)]
    if len(tramo) >= 2:   # prolongar un fotograma: el choque cae entre dos imágenes
        tramo.append(tramo[-1] + (tramo[-1] - tramo[-2]) * (1 + i - max(ks)))
    d = float(np.hypot(*(tramo[0] - b)))
    d = min([d] + [_dist_tramo(a, z, b) for a, z in zip(tramo, tramo[1:])])
    if ultimo < i - 1 and (i not in pista or d > ALCANCE_PX):
        # Aunque se la vea en i: puede ser ya rebotada, y la recta entre los dos puntos no
        # pasa por donde chocó.
        a_recorrer = float(np.hypot(*(b - pista[ultimo]))) - 2 * RADIO
        if a_recorrer <= VEL_MAX_PX * (i - ultimo + 1):
            return None
    return d


def _blanca_en(img: np.ndarray, cerca: tuple[float, float], radio: float) -> tuple[float, float] | None:
    """Centro de la blanca (mancha crema del tamaño de una bola) a menos de `radio` de un punto."""
    h, s, v = cv2.split(cv2.cvtColor(img, cv2.COLOR_BGR2HSV))
    m = ((s < 110) & (v > 150) & (h >= 8) & (h <= 45)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((17, 17), np.uint8))     # más ancho que el taco
    n, _, st, cen = cv2.connectedComponentsWithStats(m)
    mejores = [(np.hypot(cen[i][0] - cerca[0], cen[i][1] - cerca[1]), i) for i in range(1, n)
               if 600 <= st[i, cv2.CC_STAT_AREA] <= 4000]
    if not mejores or min(mejores)[0] > radio:
        return None
    return tuple(cen[min(mejores)[1]])


def _por_geometria(pista, antes, empatadas, i1) -> tuple[int, bool]:
    """De las que arrancan a la vez, la que primero corta la recta que traía la blanca."""
    ks = sorted(k for k in pista if k < i1)
    ini = pista[ks[-1]] if ks else np.array(antes[0], float)
    sig = [pista[k] for k in sorted(pista) if k >= i1]
    u = ini - pista[ks[-2]] if len(ks) >= 2 else (sig[0] - ini if sig else None)
    distancias = {}
    if u is not None and np.hypot(*u) > 3:
        u = u / np.hypot(*u)
        for n in empatadas:
            w = np.array(antes[n]) - ini
            lejos = abs(u[0] * w[1] - u[1] * w[0])
            avance = float(w @ u)
            if lejos < 2 * RADIO * 1.05 and avance > 0:
                distancias[n] = avance - np.sqrt(max(0.0, (2 * RADIO) ** 2 - lejos ** 2))
    if not distancias:
        d = {n: float(np.hypot(*(np.array(antes[n]) - ini))) for n in empatadas}
        return min(d, key=d.get), False
    o = sorted(distancias, key=distancias.get)
    segura = len(o) == 1 or distancias[o[1]] - distancias[o[0]] > RADIO * 0.5
    return o[0], segura
