"""Primer contacto de la blanca sobre una mesa dibujada (sin vídeo)."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bolas import AGUJEROS, RADIO  # noqa: E402
from contacto import primer_contacto  # noqa: E402
from mesa import SALIDA_ALTO, SALIDA_ANCHO  # noqa: E402

FPS = 30
COLOR = {0: (200, 235, 250), 3: (40, 40, 220), 9: (40, 170, 240), 12: (110, 30, 60)}   # BGR


def dibujar(pos: dict, zoom: float = 1.0) -> np.ndarray:
    img = np.full((SALIDA_ALTO, SALIDA_ANCHO, 3), (150, 150, 235), np.uint8)
    for x, y in AGUJEROS:
        cv2.circle(img, (int(x), int(y)), 40, (5, 5, 5), -1)
    for n, (x, y) in pos.items():
        c = (int(round(x)), int(round(y)))
        cv2.circle(img, c, int(RADIO), COLOR[n], -1, cv2.LINE_AA)
        cv2.circle(img, (c[0] - 6, c[1] - 6), 4, (255, 255, 255), -1)
        cv2.circle(img, (c[0] + 5, c[1] + 4), 5, (20, 20, 20) if n else (170, 200, 215), -1)
    if zoom != 1.0:
        m = cv2.getRotationMatrix2D((SALIDA_ANCHO / 2, SALIDA_ALTO / 2), 0, zoom)
        img = cv2.warpAffine(img, m, (SALIDA_ANCHO, SALIDA_ALTO), borderMode=cv2.BORDER_REPLICATE)
    return img


def tiro(antes: dict, tramos: list, zoom=lambda i: 1.0):
    """tramos: (bola, fotograma de salida, velocidad px/fotograma, fotogramas que rueda)."""
    fot, tiempos = [], []
    for i in range(75):
        pos = dict(antes)
        for n, sale, v, dura in tramos:
            k = min(max(0, i - sale + 1), dura)
            pos[n] = (pos[n][0] + v[0] * k, pos[n][1] + v[1] * k)
        fot.append(dibujar(pos, zoom(i)))
        tiempos.append(i / FPS)
    return fot, tiempos


ANTES = {0: (380, 1100), 3: (380, 700), 9: (380, 400), 12: (600, 700)}


def test_primera_de_dos_tocadas():
    # La blanca da a la 3 (fot. ~27), la 3 da a la 9
    fot, t = tiro(ANTES, [(0, 15, (0, -30), 12), (3, 27, (0, -28), 9), (9, 37, (0, -20), 10)])
    c = primer_contacto(fot, t, ANTES, {3, 9}, t_inicio=0.4)
    assert (c.primera, c.segura) == (3, True)
    assert [n for n, _ in c.orden] == [3, 9]


def test_el_zoom_del_autoenfoque_no_es_movimiento():
    def zoom(i):
        return 1.007 if 8 <= i < 14 or i > 40 else 1.0
    fot, t = tiro(ANTES, [(0, 15, (0, -30), 12), (3, 27, (0, -28), 9)], zoom)
    c = primer_contacto(fot, t, ANTES, {3}, t_inicio=0.4)
    assert (c.primera, c.segura) == (3, True)
    assert c.t_salida is not None and abs(c.t_salida - 15 / FPS) < 0.05


def test_no_toca_ninguna():
    fot, t = tiro(ANTES, [(0, 15, (-15, -20), 18)])
    c = primer_contacto(fot, t, ANTES, set(), t_inicio=0.4)
    assert (c.primera, c.segura) == (None, True)


def test_pasar_rozando_una_bola_es_dudoso():
    antes = {**ANTES, 0: (380 - 2 * RADIO - 2, 1100)}
    fot, t = tiro(antes, [(0, 15, (0, -25), 25)])
    c = primer_contacto(fot, t, antes, set(), t_inicio=0.4)
    assert c.primera is None and not c.segura


def test_dos_a_la_vez_es_dudoso():
    antes = {0: (380, 1100), 3: (380 - 22, 700), 9: (380 + 22, 700), 12: (600, 300)}
    fot, t = tiro(antes, [(0, 15, (0, -30), 12), (3, 27, (-10, -20), 9), (9, 27, (10, -20), 9)])
    c = primer_contacto(fot, t, antes, {3, 9}, t_inicio=0.4)
    assert not c.segura


def test_choque_con_la_blanca_emborronada():
    """Partida 107, turno 18: la blanca sale emborronada, da a la 12 y solo se la vuelve a ver
    ya rebotada; luego toca la 3. La primera es la 12."""
    antes = {0: (317, 1347), 12: (655, 1292), 3: (566, 642)}
    fot, tiempos = [], []
    for i in range(75):
        pos = dict(antes)
        k = i - 15
        if 0 <= k < 4:
            del pos[0]                       # emborronada: no se la reconoce
        elif k >= 4:
            pos[0] = (640 - 4 * min(k - 4, 18), 1190 - 27 * min(k - 4, 18))
            pos[12] = (655 - 12 * min(k - 3, 20), 1292 + 2 * min(k - 3, 20))
        if k >= 22:
            pos[3] = (566 - 6 * (k - 21), 642 - 8 * (k - 21))
        fot.append(dibujar(pos))
        tiempos.append(i / FPS)
    c = primer_contacto(fot, tiempos, antes, {0, 3, 12}, tiempos[15])
    assert c.primera == 12
