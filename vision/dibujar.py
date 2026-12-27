"""Dibujo de depuración: bolas detectadas con su número sobre la mesa rectificada."""
from __future__ import annotations

import cv2
import numpy as np

from bolas import RADIO, Bola

# BGR aproximados para el contorno (colores de la app, components/Bola.jsx)
_BGR = {
    "amarilla": (0, 200, 245), "azul": (168, 95, 26), "roja": (43, 43, 214), "morada": (138, 47, 107),
    "naranja": (10, 98, 232), "verde": (58, 122, 26), "granate": (26, 26, 139), "negra": (20, 20, 20),
    "blanca": (255, 255, 255), "?": (0, 255, 255),
}


def dibujar_bolas(mesa_img: np.ndarray, bolas: list[Bola]) -> np.ndarray:
    vis = mesa_img.copy()
    for b in bolas:
        c = _BGR.get(b.color, (0, 255, 255))
        centro = (int(b.x), int(b.y))
        cv2.circle(vis, centro, int(RADIO + 3), (0, 0, 0), 4)
        cv2.circle(vis, centro, int(RADIO + 3), c, 2)
        if b.tipo == "rayada":
            cv2.circle(vis, centro, int(RADIO + 8), (255, 255, 255), 1)
        txt = "?" if b.numero is None else str(b.numero)
        org = (int(b.x + RADIO + 4), int(b.y - RADIO + 4))
        cv2.putText(vis, txt, org, cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 5, cv2.LINE_AA)
        cv2.putText(vis, txt, org, cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
    return vis
