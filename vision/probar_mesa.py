"""Prueba la detección de la mesa sobre un vídeo o el directo.

Uso:
    python probar_mesa.py rtsp://127.0.0.1:8554/mesa salida/
    python probar_mesa.py /srv/billar/videos/mesa/xxx.mp4 salida/ --segundo 30

Guarda en la carpeta de salida:
    deteccion.jpg   fotograma original con las esquinas y el contorno detectados
    mascara.png     píxeles clasificados como tapete
    rectificada.jpg mesa corregida (rectángulo, lado largo vertical)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

from mesa import detectar_mesa, mascara_tapete


def leer_fotograma(fuente: str, segundo: float) -> np.ndarray:
    cap = cv2.VideoCapture(fuente, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        sys.exit(f"No se puede abrir {fuente}")
    if segundo > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, segundo * 1000)
    fotograma = None
    # En directo, descartar los primeros fotogramas (pueden venir a medias)
    for _ in range(15 if fuente.startswith("rtsp") else 1):
        ok, f = cap.read()
        if ok:
            fotograma = f
    cap.release()
    if fotograma is None:
        sys.exit("No se pudo leer ningún fotograma")
    return fotograma


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("fuente", help="ruta de vídeo o URL rtsp://")
    ap.add_argument("salida", type=Path)
    ap.add_argument("--segundo", type=float, default=0)
    args = ap.parse_args()

    img = leer_fotograma(args.fuente, args.segundo)
    args.salida.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(args.salida / "mascara.png"), mascara_tapete(img))

    mesa = detectar_mesa(img)
    if mesa is None:
        cv2.imwrite(str(args.salida / "deteccion.jpg"), img)
        sys.exit("Mesa NO detectada (ver mascara.png)")

    vis = img.copy()
    cv2.polylines(vis, [mesa.esquinas.astype(np.int32).reshape(-1, 1, 2)], True, (0, 255, 0), 3)
    for i, (x, y) in enumerate(mesa.esquinas):
        cv2.circle(vis, (int(x), int(y)), 10, (0, 255, 255), -1)
        cv2.putText(vis, str(i), (int(x) + 12, int(y) + 12), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 255), 3)
    cv2.imwrite(str(args.salida / "deteccion.jpg"), vis)
    cv2.imwrite(str(args.salida / "rectificada.jpg"), mesa.rectificar(img))

    e = mesa.esquinas
    corto = (np.linalg.norm(e[1] - e[0]) + np.linalg.norm(e[2] - e[3])) / 2
    largo = (np.linalg.norm(e[3] - e[0]) + np.linalg.norm(e[2] - e[1])) / 2
    print("Esquinas (px):", np.round(e, 1).tolist())
    print(f"Lado corto {corto:.0f} px, largo {largo:.0f} px, proporción {largo / corto:.3f}")


if __name__ == "__main__":
    main()
