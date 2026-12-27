"""Clip de un tiro: encuadre y mp4 válido."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import clips  # noqa: E402
from mesa import _mesa_desde_esquinas  # noqa: E402


def _mesa(x0, y0, x1, y1):
    return _mesa_desde_esquinas(np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]))


def test_encuadre_dentro_de_la_imagen_y_con_la_mesa_entera():
    for esq in [(170, 220, 900, 1640), (60, 100, 800, 1520), (300, 400, 1060, 1850)]:
        x, y, w, h = clips.encuadre(_mesa(*esq), 1080, 1920)
        assert x >= 0 and y >= 0 and x + w <= 1080 and y + h <= 1920
        assert x <= esq[0] and y <= esq[1] and x + w >= esq[2] and y + h >= esq[3]
        assert abs(w / h - 720 / 1280) < 0.01 and not any(v % 2 for v in (x, y, w, h))


def test_clip_conserva_duracion_y_tamano(tmp_path):
    tramo = []
    for i in range(60):   # 2 s a 30 fps
        f = np.full((1920, 1080, 3), 120, np.uint8)
        cv2.circle(f, (300 + 5 * i, 900), 25, (255, 255, 255), -1)
        tramo.append((10 + i / 30, cv2.imencode(".jpg", f)[1]))
    mp4 = clips.clip(tramo, _mesa(170, 220, 900, 1640), (1080, 1920))
    assert mp4[4:8] == b"ftyp" and mp4.find(b"moov") < mp4.find(b"mdat")   # empieza sin bajarlo entero
    (tmp_path / "c.mp4").write_bytes(mp4)
    cap = cv2.VideoCapture(str(tmp_path / "c.mp4"))
    assert (cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (720, 1280)
    assert abs(cap.get(cv2.CAP_PROP_FRAME_COUNT) / cap.get(cv2.CAP_PROP_FPS) - 2) < 0.1


def test_sin_video_suficiente_no_hay_clip():
    assert clips.clip([], _mesa(170, 220, 900, 1640), (1080, 1920)) is None


def test_tramo_con_la_senal_cortada_no_da_clip():
    jpg = cv2.imencode(".jpg", np.zeros((1920, 1080, 3), np.uint8))[1]
    tramo = [(0.0, jpg)] + [(40 + i / 30, jpg) for i in range(60)]
    assert clips.clip(tramo, _mesa(170, 220, 900, 1640), (1080, 1920)) is None
