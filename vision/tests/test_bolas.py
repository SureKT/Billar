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
from bolas import Bola, analizar, asignar_numeros, observar_mesa  # noqa: E402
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


def _rectificada(nombre: str) -> np.ndarray:
    ruta = REFERENCIA / nombre
    if not ruta.exists():
        pytest.skip("fotogramas de referencia no disponibles")
    img = cv2.imread(str(ruta))
    return detectar_mesa(img).rectificar(img)


def test_rayada_con_la_franja_hacia_arriba_no_es_la_lisa():
    """27-12, partida 103, turno 13: queda la 9 (la 1 ha entrado). Con la franja arriba su
    blanco solo asoma por los bordes y se tomaba por la 1."""
    bolas = analizar(_rectificada("nueve_franja_arriba.png"))
    amarilla = min(bolas, key=lambda b: np.hypot(b.x - 227, b.y - 994))
    assert amarilla.numero == 9
    assert 1 not in {b.numero for b in bolas}


# Plantilla de saque (tiras finas en triángulo) que se queda en la mesa tras romper
@pytest.mark.parametrize("nombre, pisando", [
    ("plantilla_vacia.png", {}),
    ("plantilla_con_bolas.png", {6: (340, 267), 5: (436, 284), 2: (359, 355)}),
])
def test_plantilla_en_la_mesa(nombre, pisando):
    rect = _rectificada(nombre)
    bolas = {b.numero: (b.x, b.y) for b in analizar(rect)}
    assert set(bolas) == set(range(1, 16)) - {10}     # la blanca y la 10 entraron en el saque
    for n, p in pisando.items():
        assert np.hypot(bolas[n][0] - p[0], bolas[n][1] - p[1]) < 8
    if not pisando:
        assert not observar_mesa(rect)[1].any()       # la plantilla sola no tapa nada


def test_una_bola_de_color_nunca_es_la_blanca():
    naranja = Bola(x=100, y=100, blanco=0.1, tono=8.5, brillo=230, extra={"fuerte": 0.85, "crema": 0.08})
    asignar_numeros([naranja], [0])
    assert naranja.numero is None


def test_rayada_con_el_casquete_hacia_la_camara():
    """27-12, partida 106: la 14 enseña casi solo su casquete blanco. Ni la blanca ni la 13."""
    bolas = analizar(_rectificada("catorce_casquete.png"))
    b = min(bolas, key=lambda b: np.hypot(b.x - 273, b.y - 422))
    assert b.numero == 14
    asignar_numeros([b], [0, 13, 14])     # aunque la blanca no esté en la mesa
    assert b.numero == 14


def _granate(x, brillo, crema):
    """Rayada oscura cuyo color dice granate (medidas de la partida 107)."""
    b = Bola(x=x, y=700.0)
    b.tono, b.brillo, b.blanco, b.negro = 5.0, brillo, 0.5, 0.0
    b.extra = {"fuerte": 0.4, "crema": crema}
    return b


def test_la_12_sin_color_se_distingue_de_la_15_por_el_brillo():
    """La compresión deja parda la morada: la más oscura de las dos es la 12, también si
    antes se había numerado al revés."""
    for previas in (None, {15: (143.0, 700.0), 12: (68.0, 700.0)}):
        doce, quince = _granate(143, 48, 0.61), _granate(68, 67, 0.36)
        asignar_numeros([doce, quince], [0, 12, 15], previas)
        assert (doce.numero, quince.numero) == (12, 15)


def test_el_brillo_no_manda_si_el_color_esta_claro():
    morada, granate = _granate(143, 75, 0.3), _granate(68, 60, 0.3)
    morada.tono = 144.0
    asignar_numeros([morada, granate], [0, 12, 15])
    assert (morada.numero, granate.numero) == (12, 15)
