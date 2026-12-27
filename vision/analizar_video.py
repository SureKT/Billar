"""Analiza grabaciones (o el directo) y lista los tiros detectados.

Uso:
    python analizar_video.py salida/ video1.mp4 [video2.mp4 ...] [--desde 550] [--hasta 900]
                             [--cache dir/] [--procesos 12]
    python analizar_video.py salida/ rtsp://127.0.0.1:8554/mesa

Varias grabaciones se tratan como una sola sesión seguida (trozos de MediaMTX).
Con grabaciones, primero se extraen las observaciones (bolas + tapados, OBS_HZ por
segundo) en paralelo por tramos, y se guardan en --cache para no repetirlo al ajustar
la lógica de tiros; después el seguidor recorre las observaciones en orden.
Guarda en salida/:
    eventos.json        lista de eventos (tiros, nuevas partidas, ajustes)
    evento_NNN.jpg      ficha: mesa antes | después, bolas metidas marcadas
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from bolas import RADIO
from tiros import OBS_HZ, Evento, Observacion, Observador, SeguidorPartida

TRAMO_S = 60.0


def _observar_tramo(ruta: str, a: float, b: float) -> list[Observacion]:
    cap = cv2.VideoCapture(ruta, cv2.CAP_FFMPEG)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.set(cv2.CAP_PROP_POS_MSEC, a * 1000)
    idx = int(round(a * fps))
    obs_ = Observador(miniaturas=True)
    salida = []
    while True:
        t = idx / fps
        if t >= b or not cap.grab():
            break
        idx += 1
        if not obs_.toca(t):
            continue
        ok, f = cap.retrieve()
        if not ok:
            break
        o = obs_.procesar(f, t)
        if o is not None:
            salida.append(o.comprimir())
    cap.release()
    return salida


def duracion(ruta: str) -> float:
    cap = cv2.VideoCapture(ruta, cv2.CAP_FFMPEG)
    d = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 30.0)
    cap.release()
    return d


def observaciones(ruta: str, cache: Path | None, procesos: int) -> list[Observacion]:
    """Observaciones de toda la grabación (t relativo a su inicio), con caché en disco."""
    destino = cache / f"{Path(ruta).stem}_{OBS_HZ:g}hz.pkl" if cache else None
    if destino and destino.exists():
        with open(destino, "rb") as fh:
            return pickle.load(fh)
    d = duracion(ruta)
    tramos = [(a, min(d, a + TRAMO_S)) for a in np.arange(0, d, TRAMO_S)]
    with ProcessPoolExecutor(procesos) as ex:
        partes = list(ex.map(_observar_tramo, [ruta] * len(tramos), *zip(*tramos)))
    todas = [o for p in partes for o in p]
    if destino:
        destino.parent.mkdir(parents=True, exist_ok=True)
        with open(destino, "wb") as fh:
            pickle.dump(todas, fh)
    return todas


def ficha(ev: Evento, ruta: Path) -> None:
    def panel(estado, titulo, marcar=()):
        img = estado.miniatura.copy() if estado.miniatura is not None else np.zeros((489, 253, 3), np.uint8)
        k = img.shape[1] / 760
        for n, (x, y) in estado.bolas.items():
            c = (0, 0, 255) if n in marcar else (255, 255, 255)
            cv2.circle(img, (int(x * k), int(y * k)), int(RADIO * k) + 3, c, 2)
            cv2.putText(img, str(n), (int(x * k) + 9, int(y * k) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3)
            cv2.putText(img, str(n), (int(x * k) + 9, int(y * k) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 1)
        cv2.putText(img, titulo, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        return img

    a = panel(ev.antes, f"antes {ev.antes.t:.0f}s", marcar=ev.metidas)
    d = panel(ev.despues, f"despues {ev.despues.t:.0f}s")
    cab = np.zeros((40, a.shape[1] * 2, 3), np.uint8)
    txt = f"{ev.tipo}{' (saque)' if ev.saque else ''}  metidas: {ev.metidas or '-'}"
    cv2.putText(cab, txt, (8, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    cv2.imwrite(str(ruta), np.vstack([cab, np.hstack([a, d])]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("salida", type=Path)
    ap.add_argument("fuentes", nargs="+")
    ap.add_argument("--desde", type=float, default=0, help="segundo de inicio (en la primera fuente)")
    ap.add_argument("--hasta", type=float, default=None, help="segundo final acumulado")
    ap.add_argument("--cache", type=Path, default=None, help="carpeta para guardar las observaciones")
    ap.add_argument("--procesos", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    args.salida.mkdir(parents=True, exist_ok=True)

    seg = SeguidorPartida(guardar_miniaturas=True)
    eventos: list[Evento] = []
    inicio = time.time()

    def atender(evs: list[Evento]) -> None:
        for ev in evs:
            eventos.append(ev)
            n = len(eventos)
            print(f"#{n:03d} {ev.resumen()}", flush=True)
            ficha(ev, args.salida / f"evento_{n:03d}.jpg")

    if args.fuentes[0].startswith("rtsp"):
        cap = cv2.VideoCapture(args.fuentes[0], cv2.CAP_FFMPEG)
        while True:
            ok, f = cap.read()
            if not ok:
                break
            t = time.time() - inicio
            if args.hasta is not None and t > args.hasta:
                break
            atender(seg.procesar(f, t))
    else:
        t0 = 0.0
        for fuente in args.fuentes:
            obs = observaciones(fuente, args.cache, args.procesos)
            print(f"{Path(fuente).name}: {len(obs)} observaciones ({time.time() - inicio:.0f} s)", flush=True)
            for o in obs:
                t = t0 + o.t
                if t < args.desde:
                    continue
                if args.hasta is not None and t > args.hasta:
                    break
                o.descomprimir()
                o.t = t
                atender(seg.observar(o))
            t0 += duracion(fuente)
            if args.hasta is not None and t0 > args.hasta:
                break

    with open(args.salida / "eventos.json", "w") as fh:
        json.dump([{"n": k + 1, "tipo": e.tipo, "t_inicio": round(e.t_inicio, 1), "t_fin": round(e.t_fin, 1),
                    "metidas": e.metidas, "movidas": sorted(e.movidas), "aparecidas": e.aparecidas,
                    "saque": e.saque, "forzado": e.forzado}
                   for k, e in enumerate(eventos)], fh, indent=1)
    print(f"{len(eventos)} eventos; {time.time() - inicio:.0f} s de proceso")


if __name__ == "__main__":
    main()
