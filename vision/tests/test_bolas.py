"""Regresión de detección y numeración de bolas con fotogramas reales etiquetados a mano.

Los fotogramas viven en el server (/srv/billar/videos/referencia, fuera de git); si no
están, los tests se saltan.
"""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bolas import analizar  # noqa: E402
from mesa import detectar_mesa  # noqa: E402

REFERENCIA = Path("/srv/billar/videos/referencia")

# 26-12-2026 15:03, luz de día, las 16 bolas sueltas. Posición en la mesa rectificada → número.
TODAS = {
    (410, 103): 6, (244, 133): 8, (55, 264): 0, (79, 349): 14, (640, 399): 1, (519, 585): 15,
    (261, 637): 3, (322, 762): 12, (193, 954): 4, (599, 996): 10, (635, 1072): 9,
    (246, 1095): 7, (66, 1145): 11, (272, 1270): 5, (125, 1309): 13, (496, 1334): 2,
}


@pytest.mark.parametrize("nombre", ["todas_150344_0.png", "todas_150345_1.png", "todas_150346_2.png"])
def test_16_bolas_numeradas(nombre):
    ruta = REFERENCIA / nombre
    if not ruta.exists():
        pytest.skip("fotogramas de referencia no disponibles")
    img = cv2.imread(str(ruta))
    mesa = detectar_mesa(img)
    assert mesa is not None
    bolas = analizar(mesa.rectificar(img))
    assert len(bolas) == 16
    for b in bolas:
        (x, y), real = min(TODAS.items(), key=lambda kv: (kv[0][0] - b.x) ** 2 + (kv[0][1] - b.y) ** 2)
        assert np.hypot(b.x - x, b.y - y) < 8, f"bola en ({b.x:.0f},{b.y:.0f}) lejos de su sitio"
        assert b.numero == real, f"({x},{y}): esperada {real}, detectada {b.numero}"


def test_identidad_estable_con_previas():
    """Con las posiciones anteriores, una bola quieta conserva su número aunque haya duda."""
    ruta = REFERENCIA / "todas_150344_0.png"
    if not ruta.exists():
        pytest.skip("fotogramas de referencia no disponibles")
    img = cv2.imread(str(ruta))
    rect = detectar_mesa(img).rectificar(img)
    previas = {n: (float(x), float(y)) for (x, y), n in TODAS.items()}
    bolas = analizar(rect, previas=previas)
    assert sorted(b.numero for b in bolas) == list(range(16))
