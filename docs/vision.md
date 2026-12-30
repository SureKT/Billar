# Visión por ordenador — anotar turnos solos

Traspaso desde la sesión `vibo` (26-11-2026). Desde el 26-12-2026 hay sistema construido
en `vision/` (ver "Estado" abajo); el resto del doc es la idea, el alcance y las decisiones.

## Por qué

Dejamos de usar la app porque **da pereza anotar cada turno**: qué bolas entran, cuándo hay
falta. El problema no es la app, es meter datos a mano. Si una cámara detecta lo que pasa en
la mesa, la app vuelve a ser cómoda de usar.

También es el proyecto con más aprendizaje real: la visión por ordenador sobre una mesa, una
luz y una cámara concretas no se resuelve escribiendo código a ciegas; hay que entender qué
pasa para ajustar y depurar con vídeo real.

## Por qué es abordable

- La mesa es un **plano en 2D** visto desde arriba, con bolas de colores conocidos.
- Los **turnos se separan solos**: entre tiro y tiro todas las bolas están quietas. Movimiento
  → quietud marca el final de un tiro.
- Una bola metida **desaparece cerca de una tronera**. La blanca metida es falta y también
  se detecta así.

## Alcance

**Sí (v1):**
- Detectar las bolas sobre la mesa y su número/color.
- Detectar el final de cada tiro (todas quietas tras haberse movido).
- Comparar antes y después: qué bolas han entrado. Blanca metida → falta.
- Proponer el turno a la app; el jugador lo confirma o corrige.

**No (de momento):**
- Faltas que dependen del contacto (qué bola tocó primero la blanca, no tocar banda…):
  se siguen marcando a mano. Son mucho más difíciles.
- Tiempo real en la primera prueba: se trabaja sobre vídeos grabados.

**Encaje con la app:** el modelo `Turno` ya guarda `bolas_metidas_json` y `faltas_ids_json`,
y hay `POST /partidas/{id}/turnos`. La visión solo tiene que producir "bolas metidas en este
tiro" y la app sigue aplicando sus reglas (`logic.evaluar_turno`). Verificar este encaje
antes de integrar.

## Montaje

- Mesa **Valley de 7 pies**, tapete **rosa**. El rosa tiene matiz rojizo: ojo con distinguir
  la bola 3 (roja) y la 7 (granate) del fondo; probablemente haya que segmentar por algo más
  que el color.
- Grabación con el **móvil desde arriba**, fijo en un soporte, viendo la mesa entera.
- La luz importa: reflejos en las bolas y sombras del jugador son el ruido principal.

## Decisiones tomadas (26-11-2026)

- **Cámara cenital**, colgada de la L del techo sobre el centro de la mesa; la mesa entera
  cabe en plano con la lente normal. Descartada la vista oblicua desde el lado corto
  (escorzo: bolas del fondo ~25 px y aplastadas, oclusiones, jugadores en medio).
- **Móvil Android, enchufado** (cable USB-C largo, sin funda, pantalla apagada, carga
  limitada al 80-85 % si el móvil lo permite). **1080p 30 fps** para sesiones largas
  (calienta menos que 4K; ~45-50 px por bola basta). Exposición y enfoque bloqueados,
  estabilización desactivada.
- **Streaming desde ya** (montado 26-11-2026): el móvil emite con *IP Webcam* (RTSP) y un
  contenedor **MediaMTX** en el homelab tira de él por Tailscale, **graba** en
  `/srv/billar/videos/mesa/` y re-sirve en `rtsp://127.0.0.1:8554/mesa`. Así las
  grabaciones de desarrollo son exactamente la imagen que llegará en directo. El código de
  `vision/` acepta archivo o URL indistintamente; el directo es cambiar la fuente.
  Doc: repo homelab `docs/mediamtx.md`.
- **Registro automático, sin confirmación**: al detectar el fin de un tiro se hace
  `POST /partidas/{id}/turnos` con `jugador_id = partida.siguiente_jugador_id`; el SSE
  existente actualiza los móviles. Las correcciones (faltas de contacto no detectadas,
  errores de detección) se hacen con la edición de turnos que ya tiene la app
  (`/turnos/{id}/editar`, `/insertar`, `/eliminar`, deshacer último).

## Estado (27-12-2026)

Cámara montada en la L del techo (vertical, 1080x1920, mesa entera centrada). MediaMTX
graba en `/srv/billar/videos/mesa/`. Código en `vision/` (README con el detalle):

| Pieza | Archivo | Estado |
|---|---|---|
| Calibración automática de la mesa (color del tapete → rectas por lado → homografía; recalibra sola si se mueve) | `mesa.py` | Hecho. 94-97 % de fotogramas detectados con jugadores encima; esquinas ±2 px; sin recalibraciones falsas. |
| Detección de bolas (no-tapete en el lecho, grupos por distancia/k-means, troneras excluidas; brazos/cuerpos que cruzan el cojín = tapado) | `bolas.py` | Hecho. 16/16 en referencia. La franja oscura del cojín (se ve por perspectiva, 12-18 px) se mide en cada lado y cuenta como tapete: bolas pegadas a banda y en la boca de tronera se ven enteras. |
| Numeración (blanco/negro/tono/brillo + asignación húngara; lisa/rayada por el blanco visible hasta el borde de la bola; bola quieta conserva número) | `bolas.py` | Hecho con luz de día. Las etiquetas lisa/rayada separan sin solape en 1663 recortes. **Sin probar con luz de noche** (prototipos de color medidos de día). |
| Tiros: mapa de bolas que persiste bajo brazos; movimiento = bolas sueltas que ruedan (compensando el temblor de imagen); estado al reposar; comparación (metidas / movidas / aparecidas); cada tiro se confirma con un segundo estado | `tiros.py` | Hecho. Sobre las 4 grabaciones del 26-12 (4 partidas, ~32 min de juego): 88 tiros, ninguna bola contada dos veces, las bolas que quedan al final de cada partida coinciden con el vídeo y la 8 de la última partida cae en su tiro. Tiros rápidos (el jugador tira 1-2 s después de pararse la blanca) salen separados. |
| Primera bola tocada por la blanca (30 fps) → falta "No toca objetivo legal" | `contacto.py` | Hecho. En las partidas 103-106 (75 tiros sin contar saques): 70 seguros, 5 dudosos, ninguna falta falsa; de las 2 faltas apuntadas, 1 segura y 1 dudosa (dos bolas casi a la vez). |
| ¿Llega alguna bola a banda? → "Falta de banda" | `banda.py` | Hecho (29-12-2026). Ver "Falta de banda". |
| Bola 9: rombo montado, números 0-9, la 9 acaba la partida, objetivo = la más baja | `tiros.py`, `servicio.py` | Hecho (29-12-2026). Ver "Bola 9". |
| Servicio en directo (RTSP → tiros → POST turno en la partida en curso) | `servicio.py` + `Dockerfile` | Hecho. Apunta los turnos si el interruptor «Automático» de la app está encendido (de serie, sí); los tiros y su vídeo se guardan siempre. |
| Analizador sin conexión con fichas antes/después por evento | `analizar_video.py` | Hecho. |

**Comparación con la app** (27-12, partidas 103-106, apuntadas a mano): 79 de 80 turnos con
las mismas bolas; el otro es una falta sin tiro (tocar bolas con el cuerpo), que la cámara
ve como `ajuste` y no registra. Reproduciendo las grabaciones a velocidad real contra una
copia de la app, con la cámara apuntando, 103-105 salen idénticas (jugadores, faltas y ganador).
Los turnos se registran 4-9 s después de pararse las bolas. Consumo con el stream activo:
~1,8 núcleos y ~1,2 GB (45 s de vídeo en memoria para mirar el contacto).

**Lecciones de las primeras partidas en directo (107 y 108, de noche)**: la compresión del vídeo
borra a ratos el color de lo muy oscuro y la 12 se ve granate, como la 15; si el color no decide,
la más oscura de las dos es la 12 (`_desempatar_oscuras`). Una blanca muy rápida sale emborronada y
no se la ve hasta que ya ha rebotado: un choque en ese hueco cuenta igual, y si se descarta una bola
que se movió antes, la primera tocada queda como dudosa y no se marca falta.

**Una sola pasada por una grabación engaña**: el resultado depende de qué 5 fotogramas por segundo
caigan. Con muestreos distintos, dos tiros de esas partidas salían mal 1 de cada 5 veces (un turno
de más), casi siempre con bola en mano. Corregido el 28-12; ahora 24 muestreos × 4 partidas = 96 de 96
iguales a la app. Para tocar `tiros.py`, comparar siempre con muchos muestreos, no con uno.

**Cámara encendida a última hora** (29-12): si arranca mientras se monta, el montaje cuenta aunque no
cambie ninguna bola de las que había visto. Antes no lo declaraba y se perdía la partida entera.

**Validado el 29-12-2026** con las 10 partidas grabadas (103-112, dos de bola 9): 24 muestreos × 10 = 240
de 240 iguales a la app. En los 58 tiros sin bola metida, las 2 faltas de banda apuntadas salen siempre
y no hay ninguna falsa. Grabaciones, turnos y copia de la base en `/srv/billar/grabaciones-prueba/`.

Qué no cuenta como tiro cuando solo cambia la blanca:
- Se mueve menos de 3 cm (`RETOQUE_PX`): la han rozado con el taco o recolocado.
- Con bola en mano en la app, desaparece o se mueve menos de 35 cm (`Evento.recolocada`; eran 15
  hasta que en la partida 109 se recolocó a 20 y 1 de cada 5 muestreos ponía un turno de más): la están
  colocando. Un tiro que no toca nada la mueve 50 cm o más, y ese sí se apunta.
- Reaparece justo donde estaba: el taco la escondía al apuntar.

Limitaciones conocidas:
- La partida se puede crear en la app antes del saque o hasta 2 min después (15 min si solo
  se ha sacado); los tiros vistos mientras tanto se recuperan. Más tarde, o si la cámara no
  vio el saque, hay que pulsar «Seguir» en la partida.
- La partida de la app tiene que ser de lo que se ha montado (triángulo = bola 8, rombo = bola 9). Si
  no coincide no se apunta nada hasta que se cree la buena.
- Faltas manuales: tocar bolas, doble golpe, tronera incorrecta, pie en el suelo, bola fuera.
  Blanca dentro y 8 ilegal las aplica la app; objetivo ilegal y falta de banda, la cámara.
- El autoenfoque del móvil hace un zoom de ±5 px: conviene fijar el enfoque en IP Webcam.
- Los tiros se anotan ~5 s después de pararse las bolas (2 s de reposo + 3 s de
  confirmación).
- Luz de noche sin probar (prototipos de color y corte lisa/rayada medidos de día).
- La **plantilla de saque** de bola 8 puede quedarse en la mesa con bolas encima: es fina
  y gris oscura, se borra de la imagen antes de buscar bolas. La de bola 9 (flecha) también.
- La grabación continua (~7 GB/h) se borra sola a los 30 días (MediaMTX). Las que sirven para
  comprobar cambios se apartan a `/srv/billar/grabaciones-prueba/`, donde no se borran. Los
  vídeos de cada tiro se guardan siempre.

## Falta de banda

Si no entra ninguna bola, tras el contacto alguna (la que sea) tiene que tocar banda.

- **Cómo se sabe que toca**: al rebotar, el centro de una bola queda siempre a la misma distancia del
  borde de la mesa rectificada: 55 px (medido en 217 rebotes, casi todos entre 49 y 65; 7 px = 1 cm).
  No hace falta reconocer el rebote: basta con cuánto se ha acercado la que más.
- **Solo se marca si es seguro**: todas las que se mueven, vistas de principio a fin, y ninguna a
  menos de 70 px. Entre "la toca" y "se queda a 2 cm" no se marca nada y se corrige a mano con
  «+ Falta»: quitar una falta que no fue molesta más que añadir una.
- Solo se mira cuando importa (sin bolas metidas ni otra falta) y se deja en cuanto una bola se
  acerca a una banda.
- Todo lo que pasa antes del contacto no cuenta: la blanca puede dar primero en banda.

## Bola 9

- **La modalidad la dice la mesa**: rombo 1-2-3-2-1 = bola 9. Desde ahí solo se buscan los números
  0-9, que además quita las confusiones entre lisas y rayadas del mismo color.
- **Objetivo**: la más baja de la mesa. Solo se marca falta si coinciden lo que se ve y lo que tiene
  apuntado la app; si no, alguien se ha equivocado y no se sabe quién.
- **La 9 con falta vuelve a la mesa** y la partida sigue. Quien manda es la app: si tras meter la 9
  la partida sigue en curso (blanca dentro, objetivo ilegal o una falta añadida a mano), la cámara
  sigue. Recolocar la 9 y la blanca a mano no es un tiro.
- Al apuntar para sacar, la mano puede parecer bolas o tapar parte del montaje: mientras la blanca y
  casi todo el montaje sigan en su sitio, nadie ha sacado.

## Interruptor «Automático»

- Está en la página de la partida y **solo aparece con la cámara emitiendo**. La
  app no ve la cámara: `vision/` manda un latido cada 2 s (`POST /api/camara/latido`) con si hay
  señal y qué partida sigue, y la respuesta le trae el ajuste. Sin latidos 10 s = sin cámara.
- Es un ajuste de la mesa, no de la partida (hay una sola cámara): se recuerda para la siguiente.
- Encendido, el formulario se pliega para no apuntar dos veces el mismo tiro; «Apuntar a mano»
  queda para las faltas que la cámara no ve. Si se corta la señal, avisa y vuelve el formulario.
- Al encenderlo a media partida solo cuentan los tiros que acaben después: los anteriores los
  apuntó, o no, una persona.
- «Seguir» engancha una partida ya empezada (cámara puesta tarde, servicio reiniciado). No se
  ofrece sin turnos: el peloteo de antes del saque acabaría apuntado.
- Si la app se está reiniciando, el turno se reintenta 30 s. Solo si rechaza la conexión: tras un
  corte a medias podría estar ya apuntado.

## Corregir y enterarse sin mirar el móvil

- **Aviso de cada turno**: al apuntar la cámara, `POST /turnos` lleva `camara: true` y la app manda
  el turno entero por SSE a los móviles con la partida abierta: mensaje breve, vibración (doble si
  hay falta) y logros. Con un turno apuntado a mano no se avisa: quien lo apunta ya lo sabe.
- El SSE reconecta solo. Antes se cerraba al primer error y el móvil pasaba a enterarse cada 15 s.
- **«+ Falta»** en el último turno, para lo que la cámara no ve. Un toque la pone o la quita.
  Sigue 10 min después de acabar: una falta al meter la 8 cambia quién gana.
- **Reasignar**: si la cámara se salta una bola, desde ahí los turnos quedan a nombre de otro. Al
  corregirlo la app calcula a quién le tocaba en los siguientes y pregunta antes de cambiarlos.
  Solo mira los descuadres que provoca esa corrección, no los que ya había.

## Modo TV

- Dibujo de la mesa con las bolas donde quedaron en el último tiro (`GET /partidas/{id}/tiros/ultimo`)
  y, al llegar el vídeo, su repetición una vez en el mismo sitio. Los dos tienen el mismo encuadre
  (9:16, el de `vision/clips.py`), así que no hay salto entre uno y otro.
- La app manda: una bola apuntada como metida no se dibuja aunque la cámara la viera.
- Si la cámara deja de seguir la partida, la TV vuelve a la vista de siempre.
- Al acabar, el vídeo del último tiro acompaña al ganador.
- Se descartó marcar en el vídeo el instante en que cae cada bola: un clip dura unos 8 s.

## Vídeo de cada tiro en la app

- **Un clip por tiro, dos formas de verlo**: en el desplegable de cada turno (▶, junto a
  «Corregir turno») y seguidos en `/partida/:id/video`, con una barra que marca bolas y faltas.
  Se descartó un feed (repetiría la lista de turnos) y guardar la partida entera (casi todo son
  esperas).
- Tabla `Tiro`, separada de `Turno`: el turno se corrige, el tiro queda como lo vio la cámara.
  Si no coinciden, el botón ▶ sale en ámbar y se dice qué bolas vio.
- Si el turno lo apuntó la cámara, el enlace va guardado. Si se apuntó a mano, se deduce al
  listar por orden y bolas (`app/logic_tiros.py`); una falta sin tiro se queda sin vídeo.
- Tamaño medido (partidas 103-106): 79 tiros, 36 MB, 0,86 MB el mayor. Se guardan en
  `CLIPS_DIR` y se borran con su partida.
- `antes_json` / `despues_json`: posición de cada bola en fracción del tapete, para la mesa del
  modo TV y las estadísticas de puntería.

Ideas futuras (no ahora):
- Estadísticas de puntería, con las posiciones guardadas.
- GPU del PC (4060 Ti) solo si hiciera falta entrenar un modelo para leer números.

## Puntería y defensa

En Estadísticas, «Ataque y defensa». **No se intenta adivinar la tronera**: medido en 111 tiros,
la dirección de la bola la acierta en 55 de 56 metidas, pero en los fallos solo es clara en 18 de
39 (rebotes, defensas, fallos grandes). Señalarla con un gesto estorbaría al jugar.

- **Ataque / deja / balance** (`app/logic_juego.py`, con todos los turnos, haya cámara o no):
  bolas propias por visita a la mesa, bolas que saca el rival en la visita siguiente, y la resta.
  Quien defiende no sale peor por meter menos. La visita del saque no cuenta.
- **Dificultad** (`app/logic_punteria.py`, solo con cámara): margen de error de los
  tres mejores tiros directos que hay desde las posiciones `antes`, pasado a probabilidad con una
  curva que se reajusta sola con los tiros guardados. Dejando fuera cada partida: 36 % metidos
  donde preveía difícil, 50 % en medio y 85 % en fácil (medido en bola 8).
- **Dificultad en bola 9**: solo se mira la más baja de la mesa, y solo si la cámara y los turnos
  coinciden en cuál es. La 9 metida con falta sigue en la mesa. Sin falta cuenta como metido
  cualquier bola (combinaciones); con falta, solo la más baja. Lleva su propia curva, que parte de la
  de bola 8: así no se mueven los datos de bola 8. **Sin validar con tiros reales.** Las
  combinaciones no suman facilidad, solo los tiros directos.
- Limitaciones: con pocos tiros es orientativo (por eso solo hay color si la diferencia supera la
  suerte); el rival no se ajusta por nivel; con las primeras 78 partidas el balance no predice al
  ganador mejor que el ataque solo (59 % frente a 60 %).

## Aura

Puntos por diversión (`app/logic_aura.py`), aparte de las estadísticas serias. La da **meter una bola
teniendo otra mucho más fácil**; un tiro difícil sin alternativa no puntúa. Suman también las rachas, el
Golden Break y la remontada; restan las faltas y perder por falta.

- Solo cuenta en partidas terminadas y grabadas: en las viejas solo se verían las faltas.
- No se guarda nada: se cambian las constantes del principio del archivo y todo se recalcula.
- Usa la curva de dificultad de partida, sin reajustar, para que una partida ya jugada no cambie de puntos.
- Cuenta igual ir **a banda teniendo un directo**, aunque sea a la misma bola, y suma más por cada banda.
  Sin saber por dónde entró (tiros sin repasar) solo se comparan bolas. Si la blanca tocó antes
  otra bola, puntúa menos: no se distingue una combinación de la chiripa.
- En bola 9 solo hay una bola a la que tirar: el aura de tiro sale de meter otra a través de ella.
- **Puntos sin calibrar con tiros reales.**

## A banda

Qué bandas toca la blanca antes de la primera bola y cada bola metida antes de entrar, y por qué tronera
(`vision/rebotes.py`). Va con el tiro: `bandas_blanca` (null = no se sabe) y `entradas`.

- Se ve en Estadísticas, «A banda», y cuenta en el aura.
- De la bola solo cuentan las metidas: en un fallo no se sabe si iba a banda aposta. De la blanca no cuentan
  los tiros que no tocan ninguna bola, por lo mismo.
- Rozar la banda corriendo casi en paralelo (menos de 12°) o dar en la boca de la tronera no es ir a banda.
- Si a una bola se la pierde de vista no se dice nada.
- **Probado con los 122 tiros grabados hasta el 30-12-2026**, revisados a ojo: las 4 bandas que hay salen
  bien, sin ninguna falsa, y se siguen 76 de 81 metidas. Se ajustó con esos mismos tiros y son solo 4:
  falta comprobarlo con tiros a banda nuevos.
- Tiros anteriores: `vision/repasar_clips.py` los mira en los vídeos guardados y, con `--guardar`, los apunta.

## Plan de la primera prueba (uno o dos fines de semana)

1. Grabar varias partidas desde arriba con el móvil, sin integración de ningún tipo.
2. Sobre esos vídeos:
   - corregir la perspectiva para ver la mesa como un rectángulo;
   - detectar las bolas en un fotograma;
   - detectar los momentos en que todo está quieto;
   - comparar dos momentos quietos y sacar qué bolas faltan.
3. Decidir con datos: si funciona razonablemente y engancha, se sigue y se integra con la
   app; si no, se descarta habiendo aprendido.

Código en una carpeta `vision/` dentro de este repo, con sus propias dependencias (OpenCV
y similares no deben entrar en la imagen de la app). **Los vídeos fuera de git** (pesan):
por ejemplo `/srv/billar/videos`.

## Cómo quiere trabajar Gerard en este proyecto

- **Prioridad (desde 26-12-2026): tener el sistema montado y funcionando** antes que
  aprender cada técnica a fondo. Claude implementa y avanza; explicaciones breves del
  porqué de cada decisión, sin frenar para pedir permiso en lo técnico.
- **No quiere escribir el código él**: Claude implementa.
- **Calibración de la mesa automática, siempre**: el móvil no queda igual cada vez que
  se coloca y la mesa se mueve con golpes; nada de marcar esquinas a mano.
- Hardware: el PC de Gerard (RTX 4060 Ti) suele estar encendido cuando se juega, pero
  el sistema corre en el server (siempre encendido). La GPU solo tendría sentido para
  entrenar un modelo (p. ej. YOLO para números de bola) si la visión clásica no basta.
- La app de billar se usa en casa con amigos; el resultado debería poder publicarse y
  servir de portfolio (un vídeo de la mesa con el marcador actualizándose solo).
