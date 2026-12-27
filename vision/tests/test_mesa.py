"""Tests de detección de mesa con imágenes sintéticas (sin vídeos en el repo)."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mesa import CalibradorMesa, detectar_mesa  # noqa: E402

# Colores medidos en la mesa real (BGR aproximados)
ROSA = (150, 140, 245)
MADERA = (40, 60, 95)
SUELO = (175, 180, 182)


def mesa_sintetica(esquinas_destino, tam=(1080, 1920), bolas=True, tapar=False):
    """Dibuja una mesa vista desde arriba y la lleva con perspectiva a esquinas_destino.

    Devuelve la imagen y las esquinas reales del tapete en la imagen final.
    """
    W, H = 600, 1160  # tapete visible, proporción ~1,93
    M = 80  # banda de madera
    base = np.full((H + 2 * M, W + 2 * M, 3), MADERA, np.uint8)
    cv2.rectangle(base, (M, M), (M + W - 1, M + H - 1), ROSA, -1)
    # troneras (negras) en esquinas y en el centro de los lados largos
    for (x, y) in [(M, M), (M + W, M), (M, M + H), (M + W, M + H), (M, M + H // 2), (M + W, M + H // 2)]:
        cv2.circle(base, (x, y), 32, (10, 10, 10), -1)
    if bolas:
        rng = np.random.default_rng(1)
        for _ in range(15):
            x, y = rng.integers(M + 40, M + W - 40), rng.integers(M + 40, M + H - 40)
            color = tuple(int(c) for c in rng.integers(0, 255, 3))
            cv2.circle(base, (int(x), int(y)), 18, color, -1)
    src_tapete = np.float32([[M, M], [M + W, M], [M + W, M + H], [M, M + H]])
    dst = np.float32(esquinas_destino)
    P = cv2.getPerspectiveTransform(src_tapete, dst)
    img = cv2.warpPerspective(base, P, tam, borderValue=SUELO)
    # La madera exterior también queda deformada; el fondo es suelo gris.
    mask = cv2.warpPerspective(np.full(base.shape[:2], 255, np.uint8), P, tam)
    fondo = np.full_like(img, SUELO)
    img = np.where(mask[..., None] > 0, img, fondo)
    if tapar:  # jugador inclinado sobre una banda larga
        cv2.ellipse(img, (int(dst[1][0]), int((dst[1][1] + dst[2][1]) / 2) - 300), (150, 110), 0, 0, 360, (60, 70, 60), -1)
    return img, dst


CASOS = {
    "recta": [[150, 190], [930, 200], [900, 1690], [150, 1670]],
    "girada": [[220, 160], [980, 260], [860, 1740], [90, 1630]],
    "perspectiva": [[200, 220], [880, 200], [960, 1720], [110, 1700]],
}


@pytest.mark.parametrize("nombre", CASOS)
def test_recupera_esquinas(nombre):
    img, reales = mesa_sintetica(CASOS[nombre])
    mesa = detectar_mesa(img)
    assert mesa is not None
    # Mismo conjunto de esquinas (el orden lo decide detectar_mesa)
    for r in reales:
        assert np.linalg.norm(mesa.esquinas - r, axis=1).min() < 6


def test_lado_largo_queda_vertical():
    # Mesa tumbada (lado largo horizontal en la imagen)
    img, _ = mesa_sintetica([[160, 150], [1660, 170], [1650, 950], [150, 930]], tam=(1920, 1080))
    mesa = detectar_mesa(img)
    assert mesa is not None
    e = mesa.esquinas
    assert np.linalg.norm(e[1] - e[0]) < np.linalg.norm(e[3] - e[0])  # primer lado = corto
    assert mesa.alto > mesa.ancho


def test_jugador_tapando_banda():
    img, reales = mesa_sintetica(CASOS["recta"], tapar=True)
    mesa = detectar_mesa(img)
    assert mesa is not None
    for r in reales:
        assert np.linalg.norm(mesa.esquinas - r, axis=1).min() < 8


def test_sin_mesa():
    img = np.full((1920, 1080, 3), SUELO, np.uint8)
    assert detectar_mesa(img) is None


def test_calibrador_ignora_ruido_y_confirma_movimiento():
    cal = CalibradorMesa(umbral_px=6, confirmaciones=3)
    a, _ = mesa_sintetica(CASOS["recta"])
    assert cal.actualizar(a) is True
    assert cal.actualizar(a) is False  # misma posición: no cambia

    movida = [[x + 40, y + 25] for x, y in CASOS["recta"]]
    b, _ = mesa_sintetica(movida)
    assert cal.actualizar(b) is False  # 1ª vez: candidata
    assert cal.actualizar(b) is False  # 2ª
    assert cal.actualizar(b) is True   # 3ª: se acepta
    for r in np.float32(movida):
        assert np.linalg.norm(cal.mesa.esquinas - r, axis=1).min() < 6
    assert cal.recalibraciones == 2


def test_calibrador_no_salta_por_un_fotograma_raro():
    cal = CalibradorMesa(umbral_px=6, confirmaciones=3)
    a, _ = mesa_sintetica(CASOS["recta"])
    b, _ = mesa_sintetica(CASOS["girada"])
    cal.actualizar(a)
    cal.actualizar(b)  # un fotograma distinto aislado
    cal.actualizar(a)
    cal.actualizar(a)
    assert cal.recalibraciones == 1
