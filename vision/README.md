# vision — anotar turnos con la cámara

Contexto, decisiones y estado: `docs/vision.md`. Dependencias propias (OpenCV no entra
en la imagen de la app).

## Instalar

```bash
cd vision
uv venv .venv && VIRTUAL_ENV=$PWD/.venv uv pip install -r requirements.txt
```

## Cómo funciona

```
cámara ─RTSP→ MediaMTX ─→ servicio.py ── 5 observaciones/s ──→ SeguidorPartida ── tiro ──→ POST /api/partidas/{id}/turnos
                │                          (bolas + tapados)     (mapa de bolas,
                └→ grabación fMP4                                 fases, eventos)
```

1. **Mesa** (`mesa.py`): color del tapete → contorno → una recta por lado → esquinas →
   homografía a un rectángulo de 760 x 1467 px (lado largo vertical). Se recalibra sola
   si el móvil o la mesa se mueven.
2. **Observación** (`bolas.observar_mesa`): lo que no es tapete en el lecho de juego se
   separa en bolas (círculos de radio ~20 px). El borde del lecho se mide en la imagen
   en cada lado (la cara del cojín más alejado de la cámara se ve por perspectiva). Lo que entra desde fuera cruzando el
   cojín (brazo, cuerpo, cabeza) no son bolas: se marca como *tapado*.
3. **Numeración** (`bolas.asignar_numeros`): fracción de blanco, negro, tono y brillo
   contra prototipos de color + asignación húngara (cada número una vez). Una bola que
   no se ha movido conserva su número.
4. **Tiros** (`tiros.SeguidorPartida`): movimiento = bolas que se mueven en tapete
   visible (brazos y taco no cuentan). En reposo se mantiene un mapa de bolas: una bola
   tapada por un brazo se da por quieta, solo se borra si su sitio se ve vacío. Tras
   cada movimiento, con la mesa asentada y todas las bolas vueltas a ver, se compara con
   el estado anterior → evento `tiro` (metidas, movidas), `nueva_partida` (triángulo),
   `colocacion` (blanca puesta a mano), `ajuste` (bolas tocadas a mano: sin bolas
   rodando o sin blanca), `dudoso` (más de 4 metidas: se perdieron de vista, no se
   aplica). Cada `tiro` se **confirma con un segundo estado** (3 s más de reposo o el
   del tiro siguiente): una "metida" que sigue en la mesa no lo estaba (`corregidas`).
   Por eso el tiro se emite unos segundos después de pararse las bolas. Fases:
   preparación → juego (saque) → fin (8 metida).
5. **Servicio** (`servicio.py`): registra cada `tiro` como turno en la partida en curso
   de la app. Solo se enlaza a una partida al ver su saque con la partida recién creada
   (sin turnos). `VISION_REGISTRAR=0` (por defecto) = modo sombra: anota lo que haría
   en `eventos.jsonl` + fichas jpg, sin escribir en la app.

## Módulos

| Archivo | Qué hace |
|---|---|
| `mesa.py` | Detección y calibración automática de la mesa. |
| `bolas.py` | Detección, rasgos de color y numeración de bolas; mapa de tapados. |
| `tiros.py` | Observaciones, mapa de bolas, fases y eventos. |
| `servicio.py` | Directo → turnos en la app (o modo sombra). |
| `analizar_video.py` | Grabaciones → lista de eventos + fichas antes/después. Caché de observaciones en paralelo. |
| `probar_mesa.py` | Depura la detección de la mesa sobre un vídeo o el directo. |
| `dibujar.py` | Dibuja bolas numeradas sobre la mesa (depuración). |

## Uso

```bash
# Tests (los de bolas usan fotogramas de /srv/billar/videos/referencia; se saltan si no están)
.venv/bin/python -m pytest -q tests

# Analizar grabaciones (trozos seguidos = una sesión). --cache evita reextraer al ajustar la lógica
.venv/bin/python analizar_video.py /tmp/salida /srv/billar/videos/mesa/2026-12-26_14-*.mp4 --desde 555 --cache /tmp/cache

# Servicio en local contra el directo, modo sombra
VISION_EVENTOS=/tmp/eventos .venv/bin/python servicio.py
```

Variables del servicio: `VISION_FUENTE` (rtsp://127.0.0.1:8554/mesa), `VISION_API`
(http://127.0.0.1:8020/api), `VISION_REGISTRAR` (0/1), `VISION_EVENTOS`
(/srv/billar/videos/eventos).
