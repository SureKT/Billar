"""Detección automática del tapete y corrección de perspectiva.

Idea: el tapete (rosa) se separa por color de la madera de las bandas y del suelo.
Del contorno de esa mancha se ajusta una recta por lado y sus cruces dan las 4
esquinas; con ellas una homografía lleva la mesa a un rectángulo fijo, con el lado
largo en vertical, donde cada píxel es una posición real de la mesa.

Las esquinas se recalculan solas (`CalibradorMesa`) porque el móvil no queda
siempre igual y la mesa puede moverse con un golpe.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# Color del tapete en HSV de OpenCV (H 0-180). Medido (26-12-2026): H 2-4, S 93-103,
# V 220-255. La madera de las bandas tiene H 11-16 y con brillos llega a V 250, así
# que lo que separa es el TONO, no el brillo. El color exacto se mide en cada
# fotograma (el tapete es el color mayoritario) para adaptarse a la luz del momento.
TAPETE_H_TOL = 4          # ± alrededor del tono medido
TAPETE_S_TOL = 45         # ± alrededor de la saturación medida
TAPETE_V_FRAC = 0.55      # brillo mínimo = fracción del brillo medido (sombras de bolas/jugadores)
TAPETE_H_BUSQUEDA = (0, 10, 170, 180)  # dónde buscar el tono del tapete (rojizo, con vuelta en 180)

# Rectángulo de salida: tapete visible (superficie + cojines rosas), lado largo vertical.
# Proporción medida en la cámara cenital (26-12-2026); la mesa Valley 7' es 1:2 en
# superficie de juego y los cojines la acercan a ~1:1,9.
SALIDA_ANCHO = 760  # ≈ resolución nativa del lado corto (1080p): bola ≈ 40 px
PROPORCION = 1.93  # largo / ancho del tapete visible
SALIDA_ALTO = round(SALIDA_ANCHO * PROPORCION)

# Validación de una detección. La cámara es cenital: la proporción apenas se deforma.
PROPORCION_VALIDA = (1.80, 2.07)
AREA_MIN = 0.12  # fracción de la imagen
# Ajuste de cada lado: puntos del contorno a menos de RESIDUO_MAX px de la recta, y
# deben cubrir al menos COBERTURA_MIN del lado (si alguien lo tapa, mejor no detectar).
RESIDUO_MAX = 3.0
COBERTURA_MIN = 0.45


@dataclass
class Mesa:
    esquinas: np.ndarray  # 4x2 float32 en la imagen original: sup-izq, sup-der, inf-der, inf-izq (de la salida)
    homografia: np.ndarray  # 3x3, imagen original -> rectángulo de salida
    ancho: int = SALIDA_ANCHO
    alto: int = SALIDA_ALTO

    def rectificar(self, img: np.ndarray) -> np.ndarray:
        return cv2.warpPerspective(img, self.homografia, (self.ancho, self.alto))

    def a_mesa(self, puntos: np.ndarray) -> np.ndarray:
        """Puntos (N,2) de la imagen original -> coordenadas del rectángulo de salida."""
        p = np.asarray(puntos, dtype=np.float32).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(p, self.homografia).reshape(-1, 2)


def color_tapete(hsv: np.ndarray) -> tuple[int, float, float] | None:
    """Mide el color del tapete: tono más frecuente entre los rojizos con color y brillo.

    Devuelve (H, S, V) medianos del tapete, o None si no hay nada parecido.
    """
    h, s, v = (c.ravel() for c in cv2.split(hsv[::4, ::4]))  # submuestreo: basta y es rápido
    b0, b1, b2, b3 = TAPETE_H_BUSQUEDA
    cand = (((h >= b0) & (h <= b1)) | ((h >= b2) & (h < b3))) & (s >= 40) & (v >= 100)
    if cand.sum() < 0.05 * h.size:
        return None
    # Histograma del tono con la vuelta en 180 desplegada: 170..179 -> -10..-1
    hc = h[cand].astype(np.int32)
    hc = np.where(hc >= 90, hc - 180, hc)
    moda = int(np.bincount(hc + 10).argmax()) - 10
    cerca = np.abs(hc - moda) <= TAPETE_H_TOL
    return moda % 180, float(np.median(s[cand][cerca])), float(np.median(v[cand][cerca]))


def mascara_tapete(img: np.ndarray) -> np.ndarray:
    """Píxeles con color de tapete (255) o no (0)."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    color = color_tapete(hsv)
    if color is None:
        return np.zeros(img.shape[:2], np.uint8)
    h0, s0, v0 = color
    h, s, v = (c.astype(np.int16) for c in cv2.split(hsv))
    dh = np.abs(h - h0)
    dh = np.minimum(dh, 180 - dh)  # distancia de tono con vuelta
    m = (dh <= TAPETE_H_TOL) & (np.abs(s - s0) <= TAPETE_S_TOL) & (v >= TAPETE_V_FRAC * v0)
    return m.astype(np.uint8) * 255


def _cruce(l1, l2) -> np.ndarray | None:
    """Intersección de dos rectas dadas como (vx, vy, x0, y0)."""
    vx1, vy1, x1, y1 = l1
    vx2, vy2, x2, y2 = l2
    det = vx1 * (-vy2) - vy1 * (-vx2)
    if abs(det) < 1e-9:
        return None
    t = ((x2 - x1) * (-vy2) - (y2 - y1) * (-vx2)) / det
    return np.array([x1 + t * vx1, y1 + t * vy1], dtype=np.float32)


def _lados_aproximados(cont: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]] | None:
    """Los 4 segmentos más largos del contorno convexo, en orden alrededor de la mesa."""
    hull = cv2.convexHull(cont)
    poli = cv2.approxPolyDP(hull, 0.004 * cv2.arcLength(hull, True), True).reshape(-1, 2).astype(np.float32)
    if len(poli) < 4:
        return None
    segs = [(poli[i], poli[(i + 1) % len(poli)]) for i in range(len(poli))]
    idx = sorted(range(len(segs)), key=lambda i: -np.linalg.norm(segs[i][1] - segs[i][0]))[:4]
    idx.sort()  # mantener el orden del contorno: lados consecutivos se cortan en una esquina
    return [segs[i] for i in idx]


def _ordenar_esquinas(c: np.ndarray) -> np.ndarray:
    """Ordena 4 esquinas para que el lado largo quede vertical en la salida.

    Devuelve sup-izq, sup-der, inf-der, inf-izq (de la salida). Con el lado largo
    horizontal en la imagen, la mesa sale girada 90°: da igual, la mesa es simétrica.
    """
    centro = c.mean(axis=0)
    ang = np.arctan2(c[:, 1] - centro[1], c[:, 0] - centro[0])
    c = c[np.argsort(ang)]  # sentido horario en coordenadas de imagen
    # Empezar por la más cercana al origen para un orden estable
    i0 = int(np.argmin(c.sum(axis=1)))
    c = np.roll(c, -i0, axis=0)
    lado01 = np.linalg.norm(c[1] - c[0])
    lado12 = np.linalg.norm(c[2] - c[1])
    if lado01 > lado12:  # el primer lado es el largo: rotar para que sea el corto
        c = np.roll(c, -1, axis=0)
    return c.astype(np.float32)


def detectar_mesa(img: np.ndarray) -> Mesa | None:
    """Busca el tapete en un fotograma. None si no hay una detección fiable."""
    alto_img, ancho_img = img.shape[:2]
    lado = min(alto_img, ancho_img)

    m = mascara_tapete(img)
    # Quitar puntos sueltos y rellenar huecos (bolas, marcas, troneras).
    k_peq = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    k_gr = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (lado // 25 | 1, lado // 25 | 1))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_peq)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k_gr)

    contornos, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contornos:
        return None
    cont = max(contornos, key=cv2.contourArea)
    if cv2.contourArea(cont) < AREA_MIN * alto_img * ancho_img:
        return None

    # Lados aproximados: los 4 segmentos más largos del contorno convexo (las troneras
    # de esquina lo achaflanan, pero esos chaflanes son cortos). Para cada lado se
    # ajusta una recta solo con los puntos del contorno pegados a él: las muescas de
    # las troneras y lo que tape un jugador quedan hacia dentro y no cuentan.
    lados = _lados_aproximados(cont)
    if lados is None:
        return None
    pts = cont.reshape(-1, 2).astype(np.float32)
    tolerancia = lado * 0.015
    rectas = []
    for a, b in lados:
        d = b - a
        largo = np.linalg.norm(d)
        u = d / largo
        n = np.array([-u[1], u[0]])
        rel = pts - a
        dist = np.abs(rel @ n)
        t = rel @ u
        # Puntos cerca del lado y lejos de las esquinas (allí están las troneras)
        sel = (dist < tolerancia) & (t > 0.08 * largo) & (t < 0.92 * largo)
        if sel.sum() < 20:
            return None
        recta = cv2.fitLine(pts[sel], cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        # Reajuste solo con los puntos pegados a la recta: una muesca poco profunda
        # (brazo, taco, cuerpo sobre la banda) ya no la tuerce.
        cand = pts[sel]
        for _ in range(2):
            vx, vy, x0, y0 = recta
            residuo = np.abs((cand[:, 0] - x0) * vy - (cand[:, 1] - y0) * vx)
            dentro = cand[residuo < RESIDUO_MAX]
            if len(dentro) < 20:
                return None
            recta = cv2.fitLine(dentro, cv2.DIST_L2, 0, 0.01, 0.01).ravel()
        # Cobertura: el contorno tiene ~1 punto por píxel de borde
        if len(dentro) < COBERTURA_MIN * 0.84 * largo:
            return None
        rectas.append(recta)

    esquinas = []
    for i in range(4):
        p = _cruce(rectas[i - 1], rectas[i])
        if p is None:
            return None
        esquinas.append(p)
    esquinas = _ordenar_esquinas(np.array(esquinas))

    # Validar: convexo, proporción de mesa, dentro (o casi) de la imagen
    if not cv2.isContourConvex(esquinas.reshape(-1, 1, 2)):
        return None
    corto = (np.linalg.norm(esquinas[1] - esquinas[0]) + np.linalg.norm(esquinas[2] - esquinas[3])) / 2
    largo = (np.linalg.norm(esquinas[3] - esquinas[0]) + np.linalg.norm(esquinas[2] - esquinas[1])) / 2
    if not (PROPORCION_VALIDA[0] <= largo / corto <= PROPORCION_VALIDA[1]):
        return None
    margen = lado * 0.05
    if (esquinas[:, 0].min() < -margen or esquinas[:, 1].min() < -margen
            or esquinas[:, 0].max() > ancho_img + margen or esquinas[:, 1].max() > alto_img + margen):
        return None

    return _mesa_desde_esquinas(esquinas)


class CalibradorMesa:
    """Mantiene la calibración al día sin dar saltos.

    - Pequeñas variaciones entre detecciones (ruido) se ignoran.
    - Si la mesa o la cámara se mueven de verdad, la nueva posición se acepta cuando
      se repite en varias detecciones seguidas (así un jugador tapando una banda no
      la descoloca).
    """

    # 10 px en la imagen ≈ 1,3 cm de mesa: por debajo no merece la pena recalibrar.
    def __init__(self, umbral_px: float = 10.0, confirmaciones: int = 5):
        self.mesa: Mesa | None = None
        self.umbral_px = umbral_px
        self.confirmaciones = confirmaciones
        self._candidatas: list[Mesa] = []
        self.recalibraciones = 0

    def actualizar(self, img: np.ndarray) -> bool:
        """Procesa un fotograma. True si la calibración ha cambiado."""
        nueva = detectar_mesa(img)
        if nueva is None:
            return False
        if self.mesa is None:
            self.mesa = nueva
            self.recalibraciones += 1
            return True
        if _desplazamiento(self.mesa, nueva) <= self.umbral_px:
            self._candidatas = []
            return False
        if self._candidatas and _desplazamiento(self._candidatas[0], nueva) > self.umbral_px:
            self._candidatas = []  # otra posición distinta: empezar de nuevo
        self._candidatas.append(nueva)
        if len(self._candidatas) >= self.confirmaciones:
            esquinas = np.median([m.esquinas for m in self._candidatas], axis=0).astype(np.float32)
            self.mesa = _mesa_desde_esquinas(esquinas)
            self._candidatas = []
            self.recalibraciones += 1
            return True
        return False


def _mesa_desde_esquinas(esquinas: np.ndarray) -> Mesa:
    destino = np.array(
        [[0, 0], [SALIDA_ANCHO - 1, 0], [SALIDA_ANCHO - 1, SALIDA_ALTO - 1], [0, SALIDA_ALTO - 1]],
        dtype=np.float32,
    )
    return Mesa(esquinas=esquinas, homografia=cv2.getPerspectiveTransform(esquinas, destino))


def _desplazamiento(a: Mesa, b: Mesa) -> float:
    """Máximo desplazamiento (px) entre las esquinas de dos calibraciones."""
    return float(np.linalg.norm(a.esquinas - b.esquinas, axis=1).max())
