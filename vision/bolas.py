"""Detección y clasificación de bolas sobre la mesa ya rectificada (ver mesa.py).

Coordenadas: las del rectángulo de salida de `Mesa.rectificar` (760 x 1467 px, lado
largo vertical). Medidas en esa imagen (26-12-2026): cojines de ~36 px, superficie de
juego 688 x 1395 px para 96,5 x 193 cm → 7,13 px/cm; bola de 5,72 cm ≈ 41 px.

Detección: lo que no es tapete dentro de la zona de juego, separado en bolas con la
transformada de distancia (cada bola es un máximo local de radio ~20 px, aunque se
toquen). Clasificación: fracción de blanco, de negro y tono dominante del resto.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from mesa import SALIDA_ALTO, SALIDA_ANCHO, color_tapete, TAPETE_H_TOL, TAPETE_S_TOL, TAPETE_V_FRAC

PX_POR_CM = 7.13
RADIO = 20.4            # px
COJIN = 36              # px de cojín en cada lado (zona sin juego)

# Centros de los agujeros de las troneras en la mesa rectificada (medidos: el agujero
# negro de esquina queda ~28 px hacia dentro de cada borde, radio ~40 px). Una bola no
# puede estar parada con el centro dentro del agujero: se caería.
AGUJEROS = np.array([
    [28, 28], [SALIDA_ANCHO - 28, 28],
    [5, SALIDA_ALTO / 2], [SALIDA_ANCHO - 5, SALIDA_ALTO / 2],
    [28, SALIDA_ALTO - 28], [SALIDA_ANCHO - 28, SALIDA_ALTO - 28],
], dtype=np.float32)
RADIO_AGUJERO = 42

# Troneras (esquinas del tapete) en coordenadas de la mesa rectificada
TRONERAS = np.array([
    [0, 0], [SALIDA_ANCHO, 0],
    [0, SALIDA_ALTO / 2], [SALIDA_ANCHO, SALIDA_ALTO / 2],
    [0, SALIDA_ALTO], [SALIDA_ANCHO, SALIDA_ALTO],
], dtype=np.float32)


@dataclass
class Bola:
    x: float
    y: float
    blanco: float = 0.0      # fracción de píxeles blancos
    negro: float = 0.0       # fracción de píxeles negros
    tono: float = -1.0       # tono dominante (H OpenCV 0-180) de los píxeles con color, -1 si no hay
    sat: float = 0.0
    brillo: float = 0.0
    tipo: str = "?"          # blanca | ocho | lisa | rayada | ?
    color: str = "?"         # amarilla, azul, roja, morada, naranja, verde, granate, negra, blanca
    numero: int | None = None
    extra: dict = field(default_factory=dict)


def mascara_no_tapete(mesa_img: np.ndarray) -> np.ndarray:
    """255 donde NO hay tapete dentro de la zona de juego (bolas, manos, taco...)."""
    return mascaras_mesa(mesa_img)[0]


BANDA_EXTERNA = COJIN - 6   # franja junto al borde (cojín) por donde entran brazos y cuerpos


LECHO_MAX = COJIN + 30   # margen máximo hasta el lecho: más es una mano apoyada, no el cojín


def limites_lecho(v: np.ndarray, v0: float) -> tuple[int, int, int, int]:
    """Margen (px desde el borde) donde empieza el lecho en cada lado (arriba, abajo,
    izquierda, derecha). La cámara no está justo encima del centro: del cojín más
    alejado se ve su cara, una franja oscura de hasta ~20 px dentro del rectángulo
    nominal. Se mide en la imagen: la fila/columna más interior cuya mediana de brillo
    (a lo largo del lado, sin las troneras; la mediana ignora las bolas) es oscura."""
    alto, ancho = v.shape
    umbral = 0.7 * v0
    m0 = COJIN + 4

    def lado(perfiles: np.ndarray) -> int:
        # perfiles[d] = mediana de brillo a d px del borde, d en [0, LECHO_MAX)
        oscuras = np.nonzero(perfiles[COJIN - 10:] < umbral)[0]
        return max(m0, COJIN - 10 + int(oscuras.max()) + 3) if len(oscuras) else m0

    cx = np.r_[100:ancho - 100]
    cy = np.r_[100:alto // 2 - 110, alto // 2 + 110:alto - 100]
    arriba = lado(np.median(v[:LECHO_MAX, cx], axis=1))
    abajo = lado(np.median(v[alto - LECHO_MAX:, cx], axis=1)[::-1])
    izq = lado(np.median(v[cy, :LECHO_MAX], axis=0))
    der = lado(np.median(v[cy, ancho - LECHO_MAX:], axis=0)[::-1])
    return arriba, abajo, izq, der


PLANTILLA_GROSOR = 21   # px: más que las tiras de la plantilla (~10) y sus esquinas (~14)
PLANTILLA_AREA_MIN = 40


def _plantilla(no: np.ndarray, s: np.ndarray, v: np.ndarray, m0: int) -> np.ndarray:
    """Píxeles de la plantilla de saque (triángulo de tiras gris oscuro que se queda en
    la mesa tras romper, a veces con bolas encima). Es lo fino, gris oscuro y que no
    llega al borde de la mesa: el taco también es fino, pero entra desde fuera. Quitarla
    evita que deforme las bolas que la pisan y que sus esquinas cuenten como tapado (el
    seguidor recordaría allí bolas que ya se han ido)."""
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (PLANTILLA_GROSOR, PLANTILLA_GROSOR))
    fino = cv2.bitwise_and(no, cv2.bitwise_not(cv2.morphologyEx(no, cv2.MORPH_OPEN, k)))
    n, et, stats, _ = cv2.connectedComponentsWithStats(fino)
    if n <= 1:
        return np.zeros(no.shape, bool)
    alto, ancho = no.shape
    oscuro = np.bincount(et[(fino > 0) & (s < 170) & (v > 30) & (v < 130)], minlength=n)
    x, y, w, h, area = (stats[:, i] for i in range(5))
    dentro = (x > m0 + 2) & (y > m0 + 2) & (x + w < ancho - m0 - 2) & (y + h < alto - m0 - 2)
    es = dentro & (area >= PLANTILLA_AREA_MIN) & (oscuro >= 0.55 * area)
    es[0] = False
    return es[et]


def mascaras_mesa(mesa_img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(no_tapete, externo).

    no_tapete: 255 donde NO hay tapete dentro de la zona de juego (bolas, manos, taco).
    externo: 255 en lo que no es tapete y entra desde fuera de la mesa cruzando el
    cojín (brazo, cuerpo, cabeza). Una bola nunca cruza el cojín: lo que toque esto no
    es una bola fiable (está tapada o pegada a una mano).
    """
    hsv = cv2.cvtColor(mesa_img, cv2.COLOR_BGR2HSV)
    color = color_tapete(hsv)
    alto, ancho = mesa_img.shape[:2]
    if color is None:
        vacio = np.zeros((alto, ancho), np.uint8)
        return vacio, vacio
    # Fuera los agujeros de las troneras (negros: parecerían bolas). Solo el círculo del
    # agujero, no toda la mancha oscura conectada: la 8 parada en la boca de una tronera
    # se funde con el negro del agujero y se perdía entera. Lo que sobresale del círculo
    # (sombra del labio) es fino y no pasa la verificación de bola.
    sin_troneras = np.full((alto, ancho), 255, np.uint8)
    for (ax, ay) in AGUJEROS:
        cv2.circle(sin_troneras, (int(round(ax)), int(round(ay))), RADIO_AGUJERO + 3, 0, -1)
    # Zona de búsqueda: el lecho de juego, empezando 4 px dentro del borde del cojín.
    h0, s0, v0 = color
    h, s, v = (c.astype(np.int16) for c in cv2.split(hsv))
    zona = np.zeros((alto, ancho), np.uint8)
    m0 = COJIN + 4
    zona[m0:alto - m0, m0:ancho - m0] = 255
    zona = cv2.bitwise_and(zona, sin_troneras)
    dh = np.abs(h - h0)
    dh = np.minimum(dh, 180 - dh)
    # Tapete con tolerancia algo mayor que para encontrar la mesa: aquí interesa que
    # las sombras de las bolas cuenten como tapete.
    tapete = (dh <= TAPETE_H_TOL + 2) & (np.abs(s - s0) <= TAPETE_S_TOL + 10) & (v >= 0.45 * v0)
    # Cara/sombra del cojín: franja oscura del tono del tapete (más saturada) que entra
    # hasta ~20 px en el lecho según dónde esté la cámara. Dentro de esa franja (medida
    # en limites_lecho) cuenta como tapete: no se pega a las bolas apoyadas en la banda,
    # y una bola en la boca de una tronera (la 8 negra, una clara) sigue viéndose entera.
    arriba, abajo, izq, der = limites_lecho(v, v0)
    franja = np.zeros((alto, ancho), bool)
    franja[m0:arriba, :] = True
    franja[alto - abajo:alto - m0, :] = True
    franja[:, m0:izq] = True
    franja[:, ancho - der:ancho - m0] = True
    tapete |= (franja & (dh <= TAPETE_H_TOL + 2) & (s >= s0 - TAPETE_S_TOL)
               & (v >= 0.3 * v0) & (v <= 0.75 * v0))
    todo = (~tapete).astype(np.uint8) * 255
    todo = cv2.morphologyEx(todo, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))

    # Externo: manchas gruesas (sin el taco ni líneas de sombra) que pisan la franja
    # del cojín, sin contar las troneras ni los primeros píxeles (madera del borde).
    grueso = cv2.bitwise_and(todo, sin_troneras)
    grueso[:4, :] = 0
    grueso[-4:, :] = 0
    grueso[:, :4] = 0
    grueso[:, -4:] = 0
    grueso = cv2.morphologyEx(grueso, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    banda = np.full((alto, ancho), 255, np.uint8)
    banda[BANDA_EXTERNA:alto - BANDA_EXTERNA, BANDA_EXTERNA:ancho - BANDA_EXTERNA] = 0
    n, et, stats, _ = cv2.connectedComponentsWithStats(grueso)
    en_banda = np.bincount(et[(banda > 0) & (grueso > 0)].ravel(), minlength=n)
    externos = [e for e in range(1, n) if en_banda[e] >= 150]
    externo = (np.isin(et, externos).astype(np.uint8) * 255) if externos else np.zeros_like(grueso)

    no = cv2.bitwise_and(todo, zona)
    # Rellenar agujeros interiores (círculo del número, brillos rosados): lo que no
    # se alcanza desde el borde rellenando el fondo es interior de una mancha.
    no = cv2.morphologyEx(no, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    fondo = no.copy()
    marco = np.zeros((alto + 2, ancho + 2), np.uint8)
    cv2.floodFill(fondo, marco, (0, 0), 255)
    huecos = cv2.bitwise_not(fondo)
    # Solo huecos pequeños (dentro de una bola), no regiones grandes encerradas
    n, et, stats, _ = cv2.connectedComponentsWithStats(huecos)
    peq = np.isin(et, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] < np.pi * RADIO ** 2])
    no[peq] = 255
    no[_plantilla(no, s, v, m0)] = 0
    # Borrar lo más fino que media bola (ya con las bolas rellenas): la línea de sombra
    # del borde del cojín (5-8 px) se pegaba a las bolas apoyadas en la banda.
    no = cv2.morphologyEx(no, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    # Una bola es convexa: rellenar el contorno convexo de las manchas de una bola
    # (el círculo del número en el borde a veces se confunde con tapete y la muerde).
    contornos, _ = cv2.findContours(no, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in contornos:
        if cv2.contourArea(c) < 1.6 * np.pi * RADIO ** 2:
            cv2.fillConvexPoly(no, cv2.convexHull(c), 255)
    return no, externo


AREA_BOLA = 1260  # px de la mancha de una bola suelta en la máscara (medido: 1090-1470)


def _verificar(no: np.ndarray, x: float, y: float, grupo: bool) -> tuple[bool, dict]:
    """¿Hay una bola centrada en (x, y)? Disco casi lleno; si está suelta, rodeada de tapete."""
    alto, ancho = no.shape
    x0, x1 = int(max(0, x - RADIO * 2)), int(min(ancho, x + RADIO * 2 + 1))
    y0, y1 = int(max(0, y - RADIO * 2)), int(min(alto, y + RADIO * 2 + 1))
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d2 = (xx - x) ** 2 + (yy - y) ** 2
    sub = no[y0:y1, x0:x1] > 0
    lleno = float(sub[d2 <= (RADIO * 0.9) ** 2].mean())
    anillo = (d2 > (RADIO * 1.25) ** 2) & (d2 <= (RADIO * 1.7) ** 2)
    fuera = float(sub[anillo].mean()) if anillo.any() else 0.0
    if grupo:
        ok = lleno >= 0.8
    else:  # suelta: si está rodeada de tapete, se tolera un mordisco (número en el borde)
        ok = (lleno >= 0.85 and fuera <= 0.6) or (lleno >= 0.72 and fuera <= 0.15)
    return ok, {"lleno": round(lleno, 2), "fuera": round(fuera, 2)}


def _centros_distancia(comp: np.ndarray, x0: int, y0: int) -> list[tuple[float, float]]:
    """Máximos de la transformada de distancia: cada bola es un máximo de radio ~R."""
    dist = cv2.distanceTransform(comp, cv2.DIST_L2, 5)
    kk = int(RADIO * 1.2) | 1
    dil = cv2.dilate(dist, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kk, kk)))
    ys, xs = np.nonzero((dist >= dil - 1e-3) & (dist >= RADIO * 0.62) & (dist <= RADIO * 1.5))
    centros: list[tuple[float, float]] = []
    for i in np.argsort(-dist[ys, xs]):
        x, y = x0 + float(xs[i]), y0 + float(ys[i])
        if all((x - cx) ** 2 + (y - cy) ** 2 > (RADIO * 1.6) ** 2 for cx, cy in centros):
            centros.append((x, y))
    return centros


def _centros_kmeans(comp: np.ndarray, x0: int, y0: int, k: int) -> list[tuple[float, float]]:
    """k-means sobre los píxeles del grupo: con círculos iguales cae en los centros."""
    ys, xs = np.nonzero(comp)
    pts = np.column_stack([xs, ys]).astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.2)
    _, _, cen = cv2.kmeans(pts, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    return [(x0 + float(cx), y0 + float(cy)) for cx, cy in cen]


COBERTURA_MIN = 0.75  # parte de una mancha de varias bolas que deben explicar sus discos


def _cobertura(comp: np.ndarray, x0: int, y0: int, bolas: list[Bola]) -> float:
    """Fracción de la mancha cubierta por los discos de sus bolas (1,15 R)."""
    discos = np.zeros_like(comp)
    for b in bolas:
        cv2.circle(discos, (int(round(b.x - x0)), int(round(b.y - y0))), int(RADIO * 1.15), 1, -1)
    return float((comp & discos).sum()) / max(1, int(comp.sum()))


_ANG = np.linspace(0, 2 * np.pi, 32, endpoint=False)


def _anillo_explicado(comp: np.ndarray, x0: int, y0: int, bola: Bola, grupo: list[Bola]) -> bool:
    """En un grupo de bolas pegadas, alrededor de cada bola (anillo a 1,3 R) solo puede
    haber tapete u otras bolas del grupo. Si la mancha sigue por donde no hay bola
    vecina, es un brazo o un taco cortado en círculos por k-means."""
    h, w = comp.shape
    xs = bola.x - x0 + 1.3 * RADIO * np.cos(_ANG)
    ys = bola.y - y0 + 1.3 * RADIO * np.sin(_ANG)
    dentro = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
    xi, yi = xs[dentro].astype(int), ys[dentro].astype(int)
    lleno = comp[yi, xi] > 0
    otras = [(b.x - x0, b.y - y0) for b in grupo if b is not bola]
    vecina = np.zeros_like(lleno)
    for ox, oy in otras:
        vecina |= (xs[dentro] - ox) ** 2 + (ys[dentro] - oy) ** 2 <= (RADIO * 1.15) ** 2
    sin_explicar = lleno & ~vecina
    return sin_explicar.sum() <= 0.25 * len(_ANG)


def detectar_bolas(mesa_img: np.ndarray, no: np.ndarray | None = None,
                   externo: np.ndarray | None = None) -> list[Bola]:
    """Bolas en la mesa rectificada (sin clasificar).

    Cada mancha de "no tapete" se cuenta por área (k bolas). Grupos pequeños: centros
    por máximos de la transformada de distancia y, si k >= 2, también por k-means; se
    queda el método que verifica más bolas. Grupos grandes (triángulo): k-means.
    Cada centro se verifica (disco lleno): así el taco (estrecho) no cuela. Una mancha
    de varias bolas que sus discos no explican (brazo, mano con bola) se descarta
    entera: es un tapado, no bolas.
    """
    if no is None:
        no, externo = mascaras_mesa(mesa_img)
    n, etiquetas, stats, _ = cv2.connectedComponentsWithStats(no)
    pisa_externo = (np.bincount(etiquetas[externo > 0].ravel(), minlength=n) if externo is not None
                    else np.zeros(n, int))
    bolas: list[Bola] = []
    for e in range(1, n):
        area = stats[e, cv2.CC_STAT_AREA]
        if area < 0.55 * AREA_BOLA:
            continue
        if pisa_externo[e] > 30:
            continue  # pegada a un brazo/cuerpo que entra desde fuera: tapado, no bolas
        x0, y0, w, h = stats[e, :4]
        comp = (etiquetas[y0:y0 + h, x0:x0 + w] == e).astype(np.uint8)
        k = max(1, int(round(area / AREA_BOLA)))
        if k > 16:
            continue  # demasiado grande para ser bolas: brazo, cuerpo...
        candidatos = []
        if k == 1:
            # Círculo mínimo que envuelve la mancha: con un mordisco en el borde (círculo
            # del número confundido con tapete) sigue siendo el círculo de la bola.
            cs, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            (cx, cy), rr = cv2.minEnclosingCircle(max(cs, key=cv2.contourArea))
            if RADIO * 0.85 <= rr <= RADIO * 1.2:
                candidatos.append([(x0 + cx, y0 + cy)])
        if k <= 3:
            candidatos.append(_centros_distancia(comp, x0, y0))
        if k >= 2:
            # Dos bolas no se solapan: centros a menos de 1,6 R = k sobrestimado (sombras
            # en el triángulo) o no son bolas (taco, brazo cortado en círculos).
            for kk in range(k, max(1, k - 3), -1):
                cen = _centros_kmeans(comp, x0, y0, kk)
                p = np.array(cen)
                d = np.hypot(p[:, None, 0] - p[None, :, 0], p[:, None, 1] - p[None, :, 1])
                if d[np.triu_indices(len(cen), 1)].min() >= RADIO * 1.6:
                    candidatos.append(cen)
                    break
        # Grosor: el centro de una bola está a ~R del borde de su mancha aunque toque a
        # otras; la culata del taco (~25 px de ancho) no pasa de ~0,5 R.
        grosor = cv2.dilate(cv2.distanceTransform(comp, cv2.DIST_L2, 5), np.ones((7, 7), np.uint8))
        mejor: list[Bola] = []
        for centros in candidatos:
            grupo = len(centros) > 1
            verificadas = []
            for x, y in centros:
                if np.min(np.hypot(AGUJEROS[:, 0] - x, AGUJEROS[:, 1] - y)) < RADIO_AGUJERO:
                    continue
                gy, gx = int(round(y - y0)), int(round(x - x0))
                if not (0 <= gy < h and 0 <= gx < w) or grosor[gy, gx] < RADIO * 0.62:
                    continue
                ok, info = _verificar(no, x, y, grupo=grupo)
                if ok:
                    info["grupo"] = len(centros)
                    verificadas.append(Bola(x=x, y=y, extra=info))
            if len(verificadas) > len(mejor):
                mejor = verificadas
        if len(mejor) >= 2:
            mejor = [b for b in mejor if _anillo_explicado(comp, x0, y0, b, mejor)]
        if mejor and k >= 2 and _cobertura(comp, x0, y0, mejor) < COBERTURA_MIN:
            continue
        bolas.extend(mejor)
    return bolas


# Prototipos de color: tono (H OpenCV) y rango de brillo (V mediano de la parte no
# blanca), medidos con la luz de casa (26-12-2026, día). El brillo es un RANGO porque
# varía mucho según dónde caiga la bola (la roja va de 143 a 251) y solo hace falta
# para separar colores de tono parecido: negra (<25) / granate (40-72) / roja (>140),
# verde y morado muy oscuros. Dentro del rango no penaliza; fuera, cuadrático.
COLORES = {
    "amarilla": (16.2, 185.0, 255.0),
    "naranja": (8.5, 185.0, 255.0),
    "roja": (179.0, 120.0, 255.0),
    "granate": (1.5, 35.0, 90.0),
    "azul": (108.5, 55.0, 180.0),
    "verde": (68.0, 22.0, 65.0),
    "morada": (141.0, 22.0, 65.0),
}
COLOR_NUMERO = {1: "amarilla", 2: "azul", 3: "roja", 4: "morada", 5: "naranja", 6: "verde", 7: "granate"}
SIGMA_TONO = 3.5
SIGMA_BRILLO = 22.0
BRILLO_NEGRA = 15.0


def tipo_de(numero: int) -> str:
    return "blanca" if numero == 0 else "ocho" if numero == 8 else "lisa" if numero < 8 else "rayada"


def color_de(numero: int) -> str:
    return "blanca" if numero == 0 else "negra" if numero == 8 else COLOR_NUMERO[numero if numero < 8 else numero - 8]


CREMA_CORTE = 0.17   # medido en 1663 recortes de 224 estados: lisas <= 0,162, rayadas >= 0,177


def _crema(mesa_img: np.ndarray, x: float, y: float) -> float:
    """Fracción de blanco de bola (crema) en el disco casi entero (0,95 R): separa lisa de
    rayada. El blanco de una rayada son sus dos casquetes; con la franja hacia arriba
    quedan justo en el borde, que `blanco` (0,8 R, para no pisar tapete) no mira. Aquí se
    llega al borde y el tapete rosa (H 0-5, S 93-120) se descarta por el tono."""
    r = RADIO * 0.95
    lado = int(r) * 2 + 3
    h, s, v = cv2.split(cv2.cvtColor(cv2.getRectSubPix(mesa_img, (lado, lado), (float(x), float(y))),
                                     cv2.COLOR_BGR2HSV))
    c = lado // 2
    yy, xx = np.mgrid[-c:c + 1, -c:c + 1]
    return float(_es_crema(h, s, v)[xx ** 2 + yy ** 2 <= r * r].mean())


# Rayada con el casquete hacia la cámara: el color es un aro de 2-3 px mezclado con lo de
# al lado, y ni tono ni brillo sirven. El color LAB medio de lo más oscuro del disco sí
# separa las siete (medianas de 186 recortes; el a* y el b* mandan, la L varía mucho).
LAB_BORDE = {"amarilla": (124, 35, 45), "azul": (17, 10, -11), "roja": (59, 40, 30), "morada": (7, 11, 0),
             "naranja": (112, 44, 42), "verde": (28, 0, 14), "granate": (27, 26, 16)}
LAB_SIGMA = np.array([25.0, 6.0, 8.0])
CASQUETE_CREMA = (0.5, 0.85)
CASQUETE_FUERTE = 0.08
CASQUETE_ARO = 0.8       # el aro de color da la vuelta entera (medido 0,94-0,96); la blanca
                         # junto a la banda solo tiene oscuro el lado de la sombra (0,46-0,50)


def _es_crema(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    return (s < 150) & (v > 140) & (((h >= 8) & (h <= 45)) | (s < 70))


def _aro(mesa_img: np.ndarray, x: float, y: float) -> float:
    """Fracción de direcciones en las que el borde de la bola no es blanco."""
    a = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    r = RADIO * np.array([[0.86], [0.90], [0.94]])
    px = cv2.remap(mesa_img, (x + r * np.cos(a)).astype(np.float32), (y + r * np.sin(a)).astype(np.float32),
                   cv2.INTER_NEAREST, borderMode=cv2.BORDER_REPLICATE)
    h, s, v = cv2.split(cv2.cvtColor(px, cv2.COLOR_BGR2HSV))
    return float((~_es_crema(h, s, v)).any(axis=0).mean())


def _lab_borde(mesa_img: np.ndarray, x: float, y: float) -> list[float]:
    r = RADIO * 0.95
    c = int(r) + 1
    lab = cv2.cvtColor(cv2.getRectSubPix(mesa_img, (2 * c + 1, 2 * c + 1), (float(x), float(y))),
                       cv2.COLOR_BGR2LAB).astype(np.float32)
    yy, xx = np.mgrid[-c:c + 1, -c:c + 1]
    disco = lab[xx ** 2 + yy ** 2 <= r * r]
    oscuro = disco[disco[:, 0] <= np.quantile(disco[:, 0], 0.08)].mean(axis=0) - (0, 128, 128)
    return [round(float(q), 1) for q in oscuro]


def caracteristicas(mesa_img: np.ndarray, bola: Bola) -> None:
    """Rellena blanco/negro/tono/brillo de la bola con los píxeles de su disco."""
    r = int(RADIO * 0.8)  # sin el borde (sombra, tapete)
    x, y = int(round(bola.x)), int(round(bola.y))
    x0, y0 = max(0, x - r), max(0, y - r)
    parche = mesa_img[y0:y + r + 1, x0:x + r + 1]
    hsv = cv2.cvtColor(parche, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float32)
    ph, pw = parche.shape[:2]
    yy, xx = np.mgrid[0:ph, 0:pw]
    dentro = (((xx + x0 - bola.x) ** 2 + (yy + y0 - bola.y) ** 2) <= r * r).ravel()
    h, s, v = hsv[dentro, 0], hsv[dentro, 1], hsv[dentro, 2]
    # El blanco de las bolas sale crema-rosado (S 80-100): "blanco" = poco saturado y claro.
    blanco = (s < 150) & (v > 175)
    negro = v < 33
    fuerte = (s >= 150) & (v >= 15)
    bola.blanco = float(blanco.mean())
    bola.negro = float(negro.mean())
    bola.extra["fuerte"] = round(float(fuerte.mean()), 2)
    bola.extra["crema"] = round(_crema(mesa_img, bola.x, bola.y), 3)
    if (CASQUETE_CREMA[0] <= bola.extra["crema"] <= CASQUETE_CREMA[1]
            and fuerte.mean() < CASQUETE_FUERTE and _aro(mesa_img, bola.x, bola.y) >= CASQUETE_ARO):
        bola.extra["lab"] = _lab_borde(mesa_img, bola.x, bola.y)
    # Brillo de la parte de color (todo lo no blanco, incluidos los píxeles oscuros):
    # es lo que separa negra (<33) / granate (41-71) / roja (143-183).
    resto = ~blanco
    bola.brillo = float(np.median(v[resto])) if resto.sum() >= 6 else 255.0
    if fuerte.sum() >= 6:
        ang = h[fuerte] / 180 * 2 * np.pi
        bola.tono = float((np.degrees(np.arctan2(np.sin(ang).mean(), np.cos(ang).mean())) / 2) % 180)
        bola.sat = float(np.median(s[fuerte]))


def distancia_color(bola: Bola, color: str) -> float:
    if color == "negra":
        return min(25.0, ((bola.brillo - BRILLO_NEGRA) / 12.0) ** 2)
    if bola.tono < 0:
        return 25.0
    t, b_min, b_max = COLORES[color]
    dt = abs(bola.tono - t)
    dt = min(dt, 180 - dt)
    # En colores oscuros el tono es poco fiable (ruido, reflejo rosa): más tolerancia.
    sigma_t = SIGMA_TONO if bola.brillo > 100 else 10.0
    fuera = max(0.0, b_min - bola.brillo, bola.brillo - b_max)
    return min(25.0, (dt / sigma_t) ** 2 + (fuera / SIGMA_BRILLO) ** 2)


def coste(bola: Bola, numero: int) -> float:
    """Coste de que `bola` sea `numero` (menor = más probable)."""
    fuerte = bola.extra.get("fuerte", 0.0)
    if numero == 0:
        if fuerte > 0.3 and bola.blanco < 0.6:
            return IMPOSIBLE
        casquete = 10.0 if "lab" in bola.extra else 0.0
        return 8 * (1 - bola.blanco) + 10 * fuerte + 8 * bola.negro + casquete
    if numero == 8:
        return distancia_color(bola, "negra") + 4 * bola.blanco
    if "lab" in bola.extra and numero > 8:
        d = (np.array(bola.extra["lab"]) - LAB_BORDE[color_de(numero)]) / LAB_SIGMA
        return min(25.0, float(d @ d) / 2)
    c = distancia_color(bola, color_de(numero))
    if fuerte < 0.03:
        c += 10
    # Lisa vs rayada: escalón en el corte medido, con algo de pendiente para que entre las
    # dos bolas de un mismo color gane como rayada la que tiene más blanco. El escalón pesa
    # más que PRIOR_QUIETA: una bola mal numerada se corrige aunque no se mueva.
    d = bola.extra.get("crema", bola.blanco) - CREMA_CORTE
    raya = 10.0 * float(np.clip(d / 0.03, -1, 1)) + 4.0 * d
    c += max(0.0, raya if numero < 8 else -raya)
    return c


IMPOSIBLE = 1000.0   # una bola de color no es la blanca aunque no queden más números

PRIOR_QUIETA = 15.0  # rebaja de coste si la bola sigue donde estaba ese número
DIST_QUIETA = 12.0   # px


# La compresión del vídeo borra a ratos el color de lo muy oscuro: la morada se ve parda,
# igual que la granate, pero conserva el brillo. Entre las dos del mismo tipo en la misma
# imagen, la morada es siempre la más oscura (56 de 56 parejas medidas, 7-44 de diferencia).
PAREJAS_OSCURAS = ((4, 7), (12, 15))
DUDA_COLOR = 8.0          # si cambiarlas entre sí cuesta menos que esto, el color no decide
BRILLO_PAREJA = 6.0


def _desempatar_oscuras(bolas: list[Bola]) -> None:
    por_numero = {b.numero: b for b in bolas if b.numero is not None}
    for morada, granate in PAREJAS_OSCURAS:
        m, g = por_numero.get(morada), por_numero.get(granate)
        if m is None or g is None or m.brillo - g.brillo < BRILLO_PAREJA:
            continue
        cambio = coste(m, granate) + coste(g, morada) - coste(m, morada) - coste(g, granate)
        if cambio < DUDA_COLOR:
            for b, n in ((m, granate), (g, morada)):
                b.numero, b.tipo, b.color = n, tipo_de(n), color_de(n)
                b.extra["coste"] = round(coste(b, n), 2)


def asignar_numeros(bolas: list[Bola], en_juego: list[int] | None = None,
                    previas: dict[int, tuple[float, float]] | None = None) -> None:
    """Asigna a cada bola un número distinto (asignación húngara de coste mínimo).

    `previas` (número -> posición en el estado anterior) estabiliza la identidad: una
    bola que no se ha movido conserva su número aunque su aspecto sea ambiguo.
    """
    from scipy.optimize import linear_sum_assignment

    numeros = list(range(16)) if en_juego is None else sorted(en_juego)
    if not bolas or not numeros:
        return
    M = np.array([[coste(b, n) for n in numeros] for b in bolas])
    if previas:
        for i, b in enumerate(bolas):
            for j, n in enumerate(numeros):
                p = previas.get(n)
                if p is not None and (b.x - p[0]) ** 2 + (b.y - p[1]) ** 2 <= DIST_QUIETA ** 2:
                    M[i, j] -= PRIOR_QUIETA
    filas, cols = linear_sum_assignment(M)
    for b in bolas:
        b.numero, b.tipo, b.color = None, "?", "?"
    for f, c in zip(filas, cols):
        if M[f, c] >= IMPOSIBLE / 2:
            continue
        n = numeros[c]
        bolas[f].numero, bolas[f].tipo, bolas[f].color = n, tipo_de(n), color_de(n)
        bolas[f].extra["coste"] = round(float(M[f, c]), 2)
    _desempatar_oscuras(bolas)


def analizar(mesa_img: np.ndarray, en_juego: list[int] | None = None,
             previas: dict[int, tuple[float, float]] | None = None) -> list[Bola]:
    """Detecta, caracteriza y numera las bolas de una mesa rectificada."""
    bolas = detectar_bolas(mesa_img)
    for b in bolas:
        caracteristicas(mesa_img, b)
    asignar_numeros(bolas, en_juego, previas)
    return bolas


ESCALA_OCUPADO = 4    # el mapa de tapados va a 1/4 de resolución (190 x 367)


def _lecho(forma: tuple[int, int]) -> np.ndarray:
    alto, ancho = forma
    m = np.zeros((alto, ancho), np.uint8)
    m[COJIN:alto - COJIN, COJIN:ancho - COJIN] = 255
    return m


def _restos(no: np.ndarray, bolas: list[Bola]) -> np.ndarray:
    """Máscara de "no tapete" que no son bolas (brazo, taco, cuerpo), solo en el lecho."""
    no = no.copy()
    for b in bolas:
        cv2.circle(no, (int(b.x), int(b.y)), int(RADIO * 1.35), 0, -1)
    # Solo dentro del lecho de juego: en el borde del cojín hay una línea de sombra fija.
    m = COJIN + 6
    no[:m, :] = 0
    no[-m:, :] = 0
    no[:, :m] = 0
    no[:, -m:] = 0
    return cv2.morphologyEx(no, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))


def observar_mesa(mesa_img: np.ndarray) -> tuple[list[Bola], np.ndarray, int]:
    """Una pasada: bolas detectadas y caracterizadas (sin numerar), mapa de tapados y
    área sin explicar.

    `tapado` (bool, 1/ESCALA_OCUPADO de resolución): zonas donde una bola podría estar
    escondida o deformada por algo encima (brazo, taco, cuerpo), dilatadas ~1,5 R.
    """
    no, externo = mascaras_mesa(mesa_img)
    bolas = detectar_bolas(mesa_img, no, externo)
    for b in bolas:
        caracteristicas(mesa_img, b)
    restos = _restos(cv2.bitwise_or(no, cv2.bitwise_and(externo, _lecho(no.shape))), bolas)
    alto, ancho = restos.shape
    e = ESCALA_OCUPADO
    peq = cv2.resize(restos, (ancho // e, alto // e), interpolation=cv2.INTER_AREA) > 0
    k = int(RADIO * 1.5 / e) * 2 + 1
    tapado = cv2.dilate(peq.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
    return bolas, tapado, int(cv2.countNonZero(restos))


def area_sin_explicar(mesa_img: np.ndarray, bolas: list[Bola]) -> int:
    """Píxeles de "no tapete" que no son bolas detectadas (brazo, taco, cuerpo...)."""
    return int(cv2.countNonZero(_restos(mascara_no_tapete(mesa_img), bolas)))
