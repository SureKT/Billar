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
   en cada lado (la cara del cojín más alejado de la cámara se ve por perspectiva). Lo
   que entra desde fuera cruzando el cojín (brazo, cuerpo, cabeza) no son bolas: se marca
   como *tapado*. La plantilla de saque (tiras finas gris oscuro) se borra antes.
3. **Numeración** (`bolas.asignar_numeros`): fracción de blanco, negro, tono y brillo
   contra prototipos de color + asignación húngara (cada número una vez). Lisa o rayada:
   blanco visible en el disco **entero** (`crema`, corte 0,17), porque con la franja hacia
   arriba solo asoma por los bordes. Si enseña casi solo el casquete, el color sale del aro
   del borde (LAB). Una bola que no se ha movido conserva su número.
4. **Tiros** (`tiros.SeguidorPartida`): movimiento = bolas que se mueven en tapete
   visible (brazos y taco no cuentan). En reposo se mantiene un mapa de bolas: una bola
   tapada por un brazo se da por quieta, solo se borra si su sitio se ve vacío. Tras
   cada movimiento, con la mesa asentada y todas las bolas vueltas a ver, se compara con
   el estado anterior → evento `tiro` (metidas, movidas), `nueva_partida` (triángulo),
   `colocacion` (blanca puesta a mano), `ajuste` (bolas tocadas a mano: sin bolas
   rodando, sin mover la blanca o con la blanca fuera de la mesa), `dudoso` (más de 4 metidas: se perdieron de vista, no se
   aplica). Cada `tiro` se **confirma con un segundo estado** (3 s más de reposo o el
   del tiro siguiente): una "metida" que sigue en la mesa no lo estaba (`corregidas`).
   Por eso el tiro se emite unos segundos después de pararse las bolas. Fases:
   preparación → juego (saque) → fin (8 metida, o 9 en bola 9). Si se juega a bola 8 o a bola 9 lo
   dice el montaje: triángulo de 15 o rombo de 9.
5. **Contacto** (`contacto.py`): los fotogramas del tiro a 30 fps → en cuál deja su sitio
   cada bola → la primera tras arrancar la blanca es la tocada (comprobando que la blanca
   llegó hasta ella y compensando el zoom del autoenfoque). Si no es legal para el grupo
   del jugador, el turno lleva la falta "No toca objetivo legal". Ante la duda (dos bolas
   a la vez, un roce) no se marca nada.
6. **Banda** (`banda.py`): si no ha entrado ninguna, se siguen las bolas a 15 fps desde el
   contacto y se mira cuánto se acercan a los bordes. Una bola que rebota queda siempre a 55 px;
   si todas las que se mueven se han visto enteras y ninguna baja de 70, "Falta de banda".
7. **Servicio** (`servicio.py`): registra cada `tiro` como turno en la partida en curso
   de la app. Solo se enlaza al ver el saque: a una partida sin turnos, o a una creada
   hasta 2 min después (los tiros esperan en cola), o cuando se pulsa «Seguir» en la app.
   Solo apunta con el interruptor «Automático» de la app encendido, que le llega en la
   respuesta del latido. Todo queda además en `eventos.jsonl` + fichas jpg.
8. **Vídeo** (`clips.py`): cada tiro de una partida enlazada se guarda en la app
   (`POST /api/partidas/{id}/tiros` + `PUT /api/tiros/{id}/clip`) con sus posiciones de antes y
   después y un mp4 de ~0,5 MB. También sin «Automático»: no toca los turnos. Va en un hilo
   aparte; si falla, el turno se apunta igual.

## Módulos

| Archivo | Qué hace |
|---|---|
| `mesa.py` | Detección y calibración automática de la mesa. |
| `bolas.py` | Detección, rasgos de color y numeración de bolas; mapa de tapados. |
| `tiros.py` | Observaciones, mapa de bolas, fases y eventos. |
| `contacto.py` | Primera bola que toca la blanca, a 30 fps. |
| `banda.py` | Si alguna bola llega a banda, a 15 fps. |
| `rebotes.py` | Bandas de la blanca antes de tocar bola; bandas y tronera de cada metida, a 30 fps. |
| `repasar_clips.py` | Lo mismo sobre los vídeos ya guardados, con dibujos para comprobarlo. |
| `clips.py` | Fotogramas del tiro → mp4 recortado a la mesa. |
| `servicio.py` | Directo → turnos en la app. |
| `analizar_video.py` | Grabaciones → lista de eventos + fichas antes/después. Caché de observaciones en paralelo. |
| `probar_mesa.py` | Depura la detección de la mesa sobre un vídeo o el directo. |
| `dibujar.py` | Dibuja bolas numeradas sobre la mesa (depuración). |

## Uso

```bash
# Tests (los de bolas usan fotogramas de /srv/billar/videos/referencia; se saltan si no están)
.venv/bin/python -m pytest -q tests

# Analizar grabaciones (trozos seguidos = una sesión). --cache evita reextraer al ajustar la lógica
.venv/bin/python analizar_video.py /tmp/salida /srv/billar/videos/mesa/2026-12-26_14-*.mp4 --desde 555 --cache /tmp/cache

# Servicio en local contra el directo. Apunta turnos: usar una copia de la app
VISION_API=http://127.0.0.1:8000/api VISION_EVENTOS=/tmp/eventos .venv/bin/python servicio.py
```

Variables del servicio: `VISION_FUENTE` (rtsp://127.0.0.1:8554/mesa), `VISION_API`
(http://127.0.0.1:8020/api), `VISION_EVENTOS`
(/srv/billar/videos/eventos).
