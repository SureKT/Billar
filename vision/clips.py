"""Vídeo de cada tiro: recorte de la mesa en mp4 pequeño (~0,5 MB) para verlo en la app."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from mesa import Mesa

ANTES_S = 1.5        # se ve el golpe de taco
DESPUES_S = -1.0     # el tiro se cierra 2 s después de pararse las bolas: sobra uno
ANCHO, ALTO = 720, 1280
MARGEN = 0.13        # alrededor del tapete: bandas, troneras y algo de suelo
CRF = 26
FPS_MIN = 10         # con menos se cortó la señal: el vídeo saldría a saltos y a otra velocidad
HILOS = 4            # el seguimiento de la mesa va por delante


def encuadre(mesa: Mesa, ancho: int, alto: int) -> tuple[int, int, int, int]:
    """Recorte x, y, w, h de la imagen con la mesa centrada y la proporción del vídeo."""
    a, b = mesa.esquinas.min(axis=0), mesa.esquinas.max(axis=0)
    cx, cy = (a + b) / 2
    w, h = (b - a) * (1 + 2 * MARGEN)
    h = max(h, w * ALTO / ANCHO)
    h = min(h, alto, ancho * ALTO / ANCHO)
    w = h * ANCHO / ALTO
    x = np.clip(cx - w / 2, 0, ancho - w)
    y = np.clip(cy - h / 2, 0, alto - h)
    return tuple(int(v) // 2 * 2 for v in (x, y, w, h))   # H.264 pide medidas pares


def codificar(jpgs: list, fps: float, caja: tuple[int, int, int, int]) -> bytes:
    """Fotogramas jpg seguidos → mp4 H.264 que se puede ver mientras se descarga."""
    x, y, w, h = caja
    with tempfile.TemporaryDirectory() as tmp:
        salida = Path(tmp) / "clip.mp4"
        orden = [
            imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin",
            "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", f"{fps:.3f}", "-i", "-",
            "-vf", f"crop={w}:{h}:{x}:{y},scale={ANCHO}:{ALTO}:out_range=tv,format=yuv420p",
            "-c:v", "libx264", "-preset", "medium", "-crf", str(CRF), "-r", "30",
            "-threads", str(HILOS), "-movflags", "+faststart", str(salida),
        ]
        p = subprocess.Popen(orden, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for j in jpgs:
                p.stdin.write(bytes(j))
        except BrokenPipeError:
            pass   # el error de ffmpeg se lee abajo
        _, err = p.communicate()
        if p.returncode:
            raise RuntimeError(f"ffmpeg: {err.decode(errors='replace')[-300:]}")
        return salida.read_bytes()


def clip(tramo: list[tuple[float, np.ndarray]], mesa: Mesa, tam: tuple[int, int]) -> bytes | None:
    """mp4 de un tramo de (instante, jpg); `tam` = ancho y alto del fotograma original."""
    if len(tramo) < 10:
        return None
    fps = (len(tramo) - 1) / max(tramo[-1][0] - tramo[0][0], 1e-3)
    if fps < FPS_MIN:
        return None
    return codificar([j for _, j in tramo], fps, encuadre(mesa, *tam))
