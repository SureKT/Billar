"""Mira los rebotes en los vídeos ya guardados de cada tiro y los compara con lo que hay en la app.

    python repasar_clips.py salida/ --db copia.db --clips carpeta/ [--partidas 103 104] [--procesos 6]
                             [--guardar http://100.73.48.106:8020/api]

La base solo se lee; mejor una copia. Con --guardar, apunta en la app lo que ha visto. Deja en salida/:
    rebotes.json      por tiro: bandas de la blanca, [bandas, tronera] de cada metida, primera bola
    tiro_NNN.jpg      los recorridos dibujados sobre la mesa, para comprobarlos a ojo
Imprime cuántas veces la primera bola tocada coincide con la que se vio en directo: mide si el vídeo
guardado, más pequeño que el original, da para esto.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from mesa import SALIDA_ALTO, SALIDA_ANCHO, detectar_mesa
from rebotes import bandas_blanca, hacia_donde, seguir
from servicio import CONTACTO_ANTES_S, CONTACTO_DESPUES_S, ENTRADA_MAX_S, _sitios, mirar_contacto, mirar_entradas
from tiros import EstadoMesa, Evento


def _estado(texto: str, t: float) -> EstadoMesa:
    return EstadoMesa(t, {int(n): (x * SALIDA_ANCHO, y * SALIDA_ALTO) for n, (x, y) in json.loads(texto or "{}").items()})


def leer(ruta: Path) -> list[tuple[float, np.ndarray]]:
    cap, res = cv2.VideoCapture(str(ruta)), []
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    while True:
        ok, f = cap.read()
        if not ok:
            return res
        res.append((len(res) / fps, cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 95])[1]))


def repasar(fila: dict, clips: Path, salida: Path) -> dict:
    cv2.setNumThreads(1)
    res = {k: fila[k] for k in ("id", "partida_id", "toca", "toca_segura")}
    res["metidas"] = json.loads(fila["metidas_json"])
    try:
        tramo = leer(clips / str(fila["partida_id"]) / f"{fila['id']}.mp4")
        mesa = next((m for _, j in tramo[::10] if (m := detectar_mesa(cv2.imdecode(j, 1)))), None)
        if mesa is None:
            return res | {"error": "no se ve la mesa"}
        t = fila["antelacion"]
        ev = Evento("tiro", t, tramo[-1][0], metidas=res["metidas"], antes=_estado(fila["antes_json"], 0),
                    despues=_estado(fila["despues_json"], tramo[-1][0]))
        c = mirar_contacto(ev, [x for x in tramo if t - CONTACTO_ANTES_S <= x[0] <= t + CONTACTO_DESPUES_S], mesa)
        blanca, entran = bandas_blanca(c, ev.antes.bolas), mirar_entradas(ev, c, tramo, mesa)
        res |= {"primera": c.primera if c else None, "primera_segura": bool(c and c.segura), "blanca": blanca,
                "entradas": {n: [e.bandas, e.tronera] for n, e in entran.items()}}
        dibujar(res, ev, c, tramo, mesa, salida / f"tiro_{fila['id']:04d}.jpg")
    except Exception as e:   # un clip malo no para los demás
        res["error"] = f"{type(e).__name__}: {e}"
    return res


def dibujar(res: dict, ev: Evento, c, tramo, mesa, ruta: Path) -> None:
    img = mesa.rectificar(cv2.imdecode(tramo[0][1], cv2.IMREAD_COLOR))
    for n, (x, y) in ev.antes.bolas.items():
        cv2.putText(img, str(n), (int(x) + 22, int(y)), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 3)

    def linea(p, color):
        p = np.array(p, float).round().astype(np.int32)
        cv2.polylines(img, [p.reshape(-1, 1, 2)], False, color, 3)
        for q in p:
            cv2.circle(img, tuple(int(v) for v in q), 5, color, -1)

    if c and c.t_contacto is not None:
        linea([c.pista[k] for k in sorted(c.pista) if k <= c.i_contacto], (255, 80, 0))
        if set(ev.metidas) - {0}:
            vistas = [np.array(_sitios(j, mesa, con_blanca=False), float).reshape(-1, 2) for t, j in tramo
                      if c.t_contacto - 0.1 <= t <= c.t_contacto - 0.1 + ENTRADA_MAX_S]
            a = ev.antes.bolas
            for n in set(ev.metidas) & set(a) - {0}:
                p = seguir(vistas, a[n], [q for m, q in a.items() if m not in (0, n)],
                           hacia_donde(c, a) if n == c.primera else None)
                linea([p[k] for k in sorted(p)], (0, 0, 220))
    cab = np.zeros((70, img.shape[1], 3), np.uint8)
    for k, txt in enumerate((f"tiro {res['id']} partida {res['partida_id']} metidas {res['metidas']}",
                             f"toca {res['primera']} blanca {res['blanca']} entradas {res['entradas']}")):
        cv2.putText(cab, txt, (8, 28 + 32 * k), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
    cv2.imwrite(str(ruta), cv2.resize(np.vstack([cab, img]), None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("salida", type=Path)
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--clips", type=Path, required=True)
    ap.add_argument("--partidas", type=int, nargs="*")
    ap.add_argument("--procesos", type=int, default=6)
    ap.add_argument("--guardar", help="API de la app donde apuntar los rebotes")
    a = ap.parse_args()
    a.salida.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    filas = [dict(f) for f in con.execute("SELECT * FROM tiro WHERE clip AND NOT saque ORDER BY id")
             if not a.partidas or f["partida_id"] in a.partidas]
    with ProcessPoolExecutor(a.procesos) as ex:
        res = list(ex.map(repasar, filas, [a.clips] * len(filas), [a.salida] * len(filas)))
    (a.salida / "rebotes.json").write_text(json.dumps(res, indent=1))

    bien = [r for r in res if "error" not in r]
    ambas = [r for r in bien if r["toca_segura"] and r["primera_segura"]]
    print(f"{len(res)} tiros, {len(res) - len(bien)} con error")
    print(f"primera bola igual que en directo: {sum(r['toca'] == r['primera'] for r in ambas)} de {len(ambas)} seguras en los dos")
    con_toca = [r for r in bien if r["primera"] is not None]
    print(f"blanca: {sum(r['blanca'] is not None for r in con_toca)} de {len(con_toca)} con respuesta, "
          f"{[(r['id'], r['blanca']) for r in con_toca if r['blanca']]} a banda antes")
    metidas = [(r, n) for r in bien for n in r["metidas"] if n]
    vistas = [(r["id"], n, *r["entradas"][n]) for r, n in metidas if n in r["entradas"]]
    print(f"metidas: {len(vistas)} de {len(metidas)} seguidas hasta la tronera, a banda: {[v for v in vistas if v[2]]}")
    for r in res:
        if "error" in r:
            print("error", r["id"], r["error"])
    if a.guardar:
        for r in bien:
            datos = json.dumps({"bandas_blanca": r["blanca"], "entradas": r["entradas"]}).encode()
            urllib.request.urlopen(urllib.request.Request(
                f"{a.guardar.rstrip('/')}/tiros/{r['id']}/rebotes", method="PUT", data=datos,
                headers={"Content-Type": "application/json"}), timeout=10).close()
        print(f"guardados {len(bien)}")


if __name__ == "__main__":
    main()
