"""Seguimiento de la partida: de fotogramas a tiros con bolas metidas.

Se observa la mesa OBS_HZ veces por segundo (`Observacion`: bolas detectadas con sus
rasgos de color + mapa de zonas tapadas por brazos/taco/cuerpo). Con eso:

1. Movimiento = movimiento de BOLAS, no de cualquier cosa: una bola visible que cambia
   de sitio, aparece o desaparece en tapete despejado. Brazos, taco y sombras no
   cuentan, así que se detecta el reposo aunque haya alguien apuntando encima.
2. Mapa de bolas: en reposo, cada observación confirma las bolas vistas, añade las
   nuevas y borra las que ya no están en su sitio *solo si ese sitio se ve* (si lo tapa
   un brazo, la bola se da por quieta). La mesa no tiene que quedar despejada nunca.
3. Tras un episodio de movimiento, cuando la mesa lleva ASENTAR_S en reposo y todas las
   bolas del mapa se han vuelto a ver (o pasa ESPERA_MAX_S), se numeran las bolas y se
   compara con el estado anterior → `Evento`.
4. Fases: preparación (bolas montadas) → juego (desde el saque) → fin (entró la 8, o la 9
   en bola 9) → preparación al montar las siguientes. En preparación y fin no hay tiros.
5. La modalidad la dice el montaje: triángulo de 15 = bola 8, rombo de 9 = bola 9. En bola 9
   solo se buscan los números 0-9.

Coordenadas de bolas: mesa rectificada (ver mesa.py / bolas.py).
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np

from bolas import ESCALA_OCUPADO, RADIO, Bola, asignar_numeros, coste, observar_mesa
from mesa import SALIDA_ALTO, SALIDA_ANCHO, CalibradorMesa

OBS_HZ = 5.0              # observaciones por segundo
RECALIBRAR_S = 2.0        # cada cuánto se revisa la calibración de la mesa
DESFASE_MAX_PX = 20.0     # temblor de imagen máximo que se compensa entre dos observaciones
QUIETA_PX = 8.0           # desplazamiento entre observaciones por debajo del cual una bola está quieta (el centro de una bola en la banda baila ~6 px)
EMPAREJAR_PX = 12.0       # distancia para reconocer una bola del mapa en una observación
FALTAS_BORRAR = 3         # observaciones seguidas sin ver una bola (en sitio visible) para borrarla
AISLADA_FUERA = 0.05      # bola suelta con tapete alrededor (anillo 1,25-1,7 R casi vacío)
ALTA_VISTAS = 3           # observaciones seguidas viendo una bola nueva en el mismo sitio para darla de alta
ASENTAR_S = 2.0           # reposo mínimo tras un movimiento para cerrar el tiro
REPOSO_MIN_S = 1.2        # reposo mínimo entre dos tiros si el segundo empieza antes de ASENTAR_S
ESTABLE_S = 1.0           # el mapa no debe haber ganado ni perdido bolas en este último rato
ESPERA_MAX_S = 8.0        # reposo máximo esperando a ver bolas tapadas antes de cerrar igualmente
MOVIDA_PX = 10.0          # desplazamiento entre estados para decir que una bola se ha movido
VISTAS_RASGOS = 7         # observaciones por bola que se combinan para numerarla
RETOQUE_PX = 25.0         # la blanca sola movida menos que esto (3 cm): la han rozado o recolocado, no es un tiro
RECOLOCAR_PX = 250.0      # ídem con bola en mano (35 cm; visto hasta 20). Un tiro que no toca nada la mueve 450 px o más
TRIANGULO_MIN = 12        # bolas pegadas para considerar que hay triángulo montado
ROMBO_PX = RADIO * 0.6    # lo que puede separarse cada bola de su sitio en el rombo ideal
SIGUE_MONTADO = 0.7       # parte de las bolas del montaje que, si siguen en su sitio, es que nadie ha sacado
METIDAS_MAX_SAQUE = 5     # más metidas en un "saque" = ruido al montar el triángulo
SAQUE_MIN_MOVIDAS = 3     # bolas que debe mover un saque (abrir el montaje)
METIDAS_MAX_TIRO = 4      # más metidas en un tiro = bolas perdidas de vista, no metidas
RESUCITAR_MAX = 2         # bolas "metidas" que pueden volver a la vez (más = basura de una mano)
CONFIRMAR_S = 3.0         # tras cerrar un tiro, reposo extra para confirmarlo con un segundo estado
BLANCA_LECTURAS = 3
ENCAJA, NO_ENCAJA = 3.0, 15.0   # coste de una numeración clara / imposible (sin la rebaja por posición)
REANUDAR_PX = 40.0        # la 8 "metida" que reaparece a esta distancia de donde estaba no había entrado
MINI = (SALIDA_ANCHO // 3, SALIDA_ALTO // 3)


# -- observaciones ---------------------------------------------------------------------

@dataclass
class Observacion:
    t: float
    bolas: list[Bola]              # detectadas y caracterizadas, sin numerar
    tapado: np.ndarray             # bool, 1/ESCALA_OCUPADO de resolución
    sin_explicar: int = 0
    mini: bytes | None = None      # JPEG de la mesa rectificada reducida (depuración/fichas)

    def tapado_en(self, x: float, y: float) -> bool:
        h, w = self.tapado.shape
        return bool(self.tapado[min(h - 1, max(0, int(y / ESCALA_OCUPADO))),
                                min(w - 1, max(0, int(x / ESCALA_OCUPADO)))])

    def tapado_cerca(self, x: float, y: float, radio: float) -> bool:
        """¿Hay algo tapando a menos de `radio` px de (x, y)?"""
        h, w = self.tapado.shape
        e = ESCALA_OCUPADO
        x0, x1 = max(0, int((x - radio) / e)), min(w, int((x + radio) / e) + 1)
        y0, y1 = max(0, int((y - radio) / e)), min(h, int((y + radio) / e) + 1)
        return bool(self.tapado[y0:y1, x0:x1].any())

    def comprimir(self) -> "Observacion":
        """Versión compacta para guardar en disco (mapa de tapados empaquetado en bits)."""
        if self.tapado.dtype == bool:
            self._forma = self.tapado.shape
            self.tapado = np.packbits(self.tapado)
        return self

    def descomprimir(self) -> "Observacion":
        if self.tapado.dtype != bool:
            h, w = self._forma
            self.tapado = np.unpackbits(self.tapado)[: h * w].reshape(h, w).astype(bool)
        return self


def observar(rect: np.ndarray, t: float, mini: bool = False) -> Observacion:
    bolas, tapado, sin = observar_mesa(rect)
    jpg = None
    if mini:
        ok, buf = cv2.imencode(".jpg", cv2.resize(rect, MINI, interpolation=cv2.INTER_AREA),
                               [cv2.IMWRITE_JPEG_QUALITY, 75])
        jpg = buf.tobytes() if ok else None
    return Observacion(t=t, bolas=bolas, tapado=tapado, sin_explicar=sin, mini=jpg)


class Observador:
    """Fotogramas → observaciones a OBS_HZ, con calibración automática de la mesa."""

    def __init__(self, miniaturas: bool = False, hz: float = OBS_HZ):
        self.calibrador = CalibradorMesa()
        self.miniaturas = miniaturas
        self.periodo = 1.0 / hz
        self._t_calib = -1e9
        self._t_obs = -1e9

    def toca(self, t: float) -> bool:
        return t - self._t_obs >= self.periodo - 1e-6

    def procesar(self, fotograma: np.ndarray, t: float) -> Observacion | None:
        if not self.toca(t):
            return None
        if t - self._t_calib >= RECALIBRAR_S or self.calibrador.mesa is None:
            self.calibrador.actualizar(fotograma)
            self._t_calib = t
        mesa = self.calibrador.mesa
        if mesa is None:
            return None
        self._t_obs = t
        return observar(mesa.rectificar(fotograma), t, self.miniaturas)


# -- estados y eventos ------------------------------------------------------------------

@dataclass
class EstadoMesa:
    t: float
    bolas: dict[int, tuple[float, float]]
    montaje: str | None = None            # "bola8" (triángulo) | "bola9" (rombo): listas para sacar
    miniatura: np.ndarray | None = None   # mesa rectificada reducida, para depurar

    @property
    def numeros(self) -> set[int]:
        return set(self.bolas)


@dataclass
class Evento:
    tipo: str                    # tiro | colocacion | nueva_partida | ajuste | preparacion | dudoso | reanudada
    t_inicio: float              # comienzo del movimiento
    t_fin: float                 # estado confirmado tras el movimiento
    metidas: list[int] = field(default_factory=list)
    movidas: list[int] = field(default_factory=list)
    aparecidas: list[int] = field(default_factory=list)
    antes: EstadoMesa | None = None
    despues: EstadoMesa | None = None
    saque: bool = False
    forzado: bool = False        # cerrado sin haber vuelto a ver todas las bolas tapadas
    corregidas: list[int] = field(default_factory=list)   # "metidas" que al confirmar seguían en la mesa
    modalidad: str = "bola8"

    @property
    def acaba(self) -> bool:
        """Entra la bola que acaba la partida (la 9 con la blanca vuelve a la mesa)."""
        return 8 in self.metidas if self.modalidad == "bola8" else 9 in self.metidas and 0 not in self.metidas

    @property
    def recorrido_blanca(self) -> float | None:
        """Si lo único que ha cambiado es la blanca, cuánto se ha movido (inf: ya no está)."""
        if self.saque or not (self.antes and self.despues) or {*self.metidas, *self.movidas, *self.aparecidas} - {0}:
            return None
        a, d = self.antes.bolas.get(0), self.despues.bolas.get(0)
        return float(np.hypot(*np.subtract(a, d))) if a and d else float("inf")

    @property
    def recolocada(self) -> bool:
        """Con bola en mano: han vuelto a coger la blanca o la han empujado un poco."""
        r = self.recorrido_blanca
        return r is not None and (r == float("inf") or r <= RECOLOCAR_PX)

    def resumen(self) -> str:
        m = ",".join(map(str, self.metidas)) or "-"
        extra = ((" saque" if self.saque else "") + (" forzado" if self.forzado else "")
                 + (f" corregidas {self.corregidas}" if self.corregidas else ""))
        return (f"{_hms(self.t_inicio)}–{_hms(self.t_fin)} {self.tipo:13s} metidas [{m}] "
                f"movidas {sorted(self.movidas)} aparecidas {sorted(self.aparecidas)}{extra}")


def _hms(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


@dataclass
class _BolaMapa:
    x: float
    y: float
    t_alta: float
    t_vista: float
    vistas: list[Bola] = field(default_factory=list)
    faltas: int = 0
    limpias: int = 0          # veces vista sin nada tapando cerca (para darla de alta)

    def rasgos(self) -> Bola:
        """Bola con los rasgos combinados (mediana) de sus mejores observaciones."""
        vs = sorted(self.vistas, key=lambda b: -b.extra.get("lleno", 0))[:VISTAS_RASGOS]
        b = Bola(x=self.x, y=self.y)
        b.blanco = float(np.median([v.blanco for v in vs]))
        b.negro = float(np.median([v.negro for v in vs]))
        b.brillo = float(np.median([v.brillo for v in vs]))
        b.extra["fuerte"] = float(np.median([v.extra.get("fuerte", 0.0) for v in vs]))
        cremas = [v.extra["crema"] for v in vs if "crema" in v.extra]
        if cremas:
            b.extra["crema"] = float(np.median(cremas))
        labs = [v.extra["lab"] for v in vs if "lab" in v.extra]
        if len(labs) > len(vs) / 2:
            b.extra["lab"] = [float(q) for q in np.median(labs, axis=0)]
        tonos = [v.tono for v in vs if v.tono >= 0]
        if tonos:
            ang = np.radians(np.array(tonos) * 2)
            b.tono = float((np.degrees(np.arctan2(np.sin(ang).mean(), np.cos(ang).mean())) / 2) % 180)
            b.sat = float(np.median([v.sat for v in vs if v.tono >= 0]))
        b.extra["vistas"] = len(self.vistas)
        b.extra["suelta"] = float(np.mean([v.extra.get("grupo", 1) == 1 for v in self.vistas]))
        return b


def hay_triangulo(posiciones: list[tuple[float, float]]) -> bool:
    """¿Hay un triángulo montado? TRIANGULO_MIN bolas o más, cada una con al menos dos
    vecinas casi tocándose (2,6 R: con k-means los centros de un triángulo bailan unos
    píxeles) y todas dentro del círculo del triángulo (5,5 R alrededor de una de ellas).
    En juego hay racimos, pero nunca 12 bolas pegadas así."""
    if len(posiciones) < TRIANGULO_MIN:
        return False
    p = np.array(posiciones)
    d = np.hypot(p[:, None, 0] - p[None, :, 0], p[:, None, 1] - p[None, :, 1])
    vecinas = ((d <= RADIO * 2.6) & (d > 0)).sum(axis=1)
    q = p[vecinas >= 2]
    if len(q) < TRIANGULO_MIN:
        return False
    dq = np.hypot(q[:, None, 0] - q[None, :, 0], q[:, None, 1] - q[None, :, 1])
    return int((dq <= RADIO * 5.5).sum(axis=1).max()) >= TRIANGULO_MIN


_ROMBO = np.array([((i - (n - 1) / 2) * 2 * RADIO, (fila - 2) * np.sqrt(3) * RADIO)
                   for fila, n in enumerate((1, 2, 3, 2, 1)) for i in range(n)])


def hay_rombo(posiciones: list[tuple[float, float]]) -> bool:
    """¿Está montado el rombo de bola 9 (filas 1-2-3-2-1)? Un grupo de nueve bolas pegadas
    que encajan en él una a una. Un triángulo a medio montar puede tener nueve, pero no con esa
    forma. Lo que haya fuera del grupo no importa: la blanca, o una mano que parece bolas."""
    if len(posiciones) < 9:
        return False
    from scipy.sparse.csgraph import connected_components
    p = np.array(posiciones)
    d = np.hypot(p[:, None, 0] - p[None, :, 0], p[:, None, 1] - p[None, :, 1])
    n, grupo = connected_components(d <= RADIO * 2.6, directed=False)
    return any(_es_rombo(p[grupo == g]) for g in range(n) if (grupo == g).sum() == 9)


def _es_rombo(q: np.ndarray) -> bool:
    from scipy.optimize import linear_sum_assignment
    q = q - q.mean(axis=0)
    _, _, ejes = np.linalg.svd(q)
    largo = ejes[0]                       # el rombo es más largo que ancho y simétrico
    ideal = _ROMBO @ np.array([[-largo[1], largo[0]], largo])
    dist = np.hypot(q[:, None, 0] - ideal[None, :, 0], q[:, None, 1] - ideal[None, :, 1])
    return bool(dist[linear_sum_assignment(dist)].max() <= ROMBO_PX)


def montaje(posiciones: list[tuple[float, float]]) -> str | None:
    """Modalidad de las bolas montadas, o None si no hay ningún montaje."""
    return "bola8" if hay_triangulo(posiciones) else "bola9" if hay_rombo(posiciones) else None


def _suelta(b: Bola) -> bool:
    return b.extra.get("grupo", 1) == 1


def _desfase_global(a: Observacion, b: Observacion) -> np.ndarray:
    """Desplazamiento común de toda la imagen entre dos observaciones (estabilización del
    móvil, vibración del soporte): la mediana de lo que se mueve cada bola respecto a su
    vecina más cercana, si la mayoría lo comparte. Si no, (0, 0)."""
    pa = np.array([(x.x, x.y) for x in a.bolas]).reshape(-1, 2)
    pb = np.array([(x.x, x.y) for x in b.bolas]).reshape(-1, 2)
    if len(pa) < 3 or len(pb) < 3:
        return np.zeros(2)
    d = pb[:, None, :] - pa[None, :, :]
    dist = np.hypot(d[..., 0], d[..., 1])
    j = dist.argmin(axis=1)
    cerca = dist[np.arange(len(pb)), j] <= DESFASE_MAX_PX
    if cerca.sum() < 3:
        return np.zeros(2)
    dd = d[np.arange(len(pb)), j][cerca]
    med = np.median(dd, axis=0)
    if np.hypot(*med) < 2 or (np.hypot(*(dd - med).T) <= 4).mean() < 0.6:
        return np.zeros(2)
    return med


def _indicios(a: Observacion, b: Observacion) -> list[Bola]:
    """Bolas que indican movimiento entre dos observaciones consecutivas: bolas sueltas
    que cambian de sitio, aparecen o desaparecen en tapete visible en ambas.
    Solo sueltas y enteras: en grupos de bolas pegadas (triángulo) o en una bola mordida
    (boca de tronera) el centro se estima peor y baila unos píxeles aunque nada se mueva.
    Un desplazamiento común a toda la mesa (la imagen tiembla) no es movimiento."""
    desfase = _desfase_global(a, b)
    pa = np.array([(x.x, x.y) for x in a.bolas]).reshape(-1, 2) + desfase
    pb = np.array([(x.x, x.y) for x in b.bolas]).reshape(-1, 2)
    res: list[Bola] = []
    for bolas, otras, d0 in ((b.bolas, pa, np.zeros(2)), (a.bolas, pb, desfase)):
        for bola in bolas:
            if not (_suelta(bola) and _entera(bola)):
                continue
            x, y = bola.x + d0[0], bola.y + d0[1]
            d = np.min(np.hypot(otras[:, 0] - x, otras[:, 1] - y)) if len(otras) else 1e9
            if d <= QUIETA_PX:
                continue
            if a.tapado_en(x, y) or b.tapado_en(x, y):
                continue  # entra o sale de una zona tapada: no se sabe
            res.append(bola)
    return res


def _movimiento(a: Observacion, b: Observacion) -> int:
    return len(_indicios(a, b))


def _es_blanca(b: Bola) -> bool:
    """Aspecto de bola blanca (rodando incluida): casi todo blanco y nada de color fuerte."""
    return b.blanco >= 0.9 and b.extra.get("fuerte", 0.0) <= 0.05


def _entera(b: Bola) -> bool:
    return b.extra.get("lleno", 1.0) >= 0.85


# -- seguidor -------------------------------------------------------------------------

class SeguidorPartida:
    """Alimentar con `procesar(fotograma, t)` (o `observar(obs)`); devuelve los eventos."""

    def __init__(self, guardar_miniaturas: bool = False):
        self.observador = Observador(miniaturas=guardar_miniaturas)
        self.prev: Observacion | None = None
        self.mapa: list[_BolaMapa] = []
        self._candidatas: list[_BolaMapa] = []
        self._ultima_final: tuple[float, float] | None = None   # dónde estaba la 8 (o la 9) al darla por metida
        self._sobrantes: list[tuple[float, float]] = []      # bolas sin número en el último estado
        self._rodaron = False                                # hubo bolas rodando desde el último estado
        self._por_confirmar: Evento | None = None            # último tiro, pendiente de confirmar
        self._obs_estado: Observacion | None = None          # observación del último estado
        self._t_estado = -1e9
        self.estado: EstadoMesa | None = None       # último estado confirmado
        self.fase = "desconocida"                    # desconocida | preparacion | juego | fin
        self.modalidad = "bola8"
        self.en_juego: set[int] = set(range(16))
        self._pedidos: deque[Callable[[], None]] = deque()   # de otro hilo, para la próxima observación
        self._ind_prev = 0
        self._blanca_prev = False
        self._blanca_vista = False                   # la blanca ha estado en la mesa desde el último estado
        self._blanca_quieta: list[tuple[float, float, int]] = []   # sitios con una blanca y lecturas seguidas
        self._mov_inicio: float | None = None        # inicio del movimiento aún sin cerrar
        self._quieto_desde: float | None = None
        self._pendiente = False                      # hubo movimiento desde el último estado
        self._t_cambio_mapa = -1e9                   # última vez que el mapa ganó o perdió una bola
        self.movimiento = 0                          # indicios de la última observación (depuración)

    @property
    def calibrador(self) -> CalibradorMesa:
        return self.observador.calibrador

    @property
    def todas(self) -> set[int]:
        """Números con los que se juega."""
        return set(range(16 if self.modalidad == "bola8" else 10))

    @property
    def final(self) -> int:
        """Bola que acaba la partida."""
        return 8 if self.modalidad == "bola8" else 9

    # -- lo que dice la app (se puede llamar desde otro hilo) ------------------------------
    def jugar_a(self, modalidad: str) -> None:
        """Se sigue una partida ya empezada, sin haber visto el montaje."""
        self._pedidos.append(lambda: self._cambiar_modalidad(modalidad))

    def sigue(self) -> None:
        """La 9 ha entrado con falta: vuelve a la mesa y se sigue jugando."""
        self._pedidos.append(self._reabrir)

    def _cambiar_modalidad(self, modalidad: str) -> None:
        if modalidad != self.modalidad:
            self.modalidad = modalidad
            self.en_juego = self.todas

    def _reabrir(self) -> None:
        if self.fase == "fin":
            self.fase = "juego"
            self.en_juego |= {self.final}

    def procesar(self, fotograma: np.ndarray, t: float) -> list[Evento]:
        obs = self.observador.procesar(fotograma, t)
        return self.observar(obs) if obs is not None else []

    def observar(self, obs: Observacion) -> list[Evento]:
        while self._pedidos:
            self._pedidos.popleft()()
        eventos: list[Evento] = []
        if self.prev is None:
            self.prev = obs
            self._quieto_desde = obs.t
            self._pendiente = True     # primer estado en cuanto haya reposo
            self._mov_inicio = obs.t
            self._actualizar_mapa(obs)
            return eventos
        # Una bola que reaparece donde estaba no se ha movido: la escondía un taco al apuntar
        ahora = {id(b) for b in obs.bolas}
        indicios = [b for b in _indicios(self.prev, obs) if id(b) not in ahora or not self._conocida(b)]
        ind = len(indicios)
        blanca = any(_es_blanca(b) for b in indicios)
        self.movimiento = ind
        self._ver_blanca(obs)
        # Una bola que parpadea una vez no es movimiento; dos indicios o dos seguidas, sí
        moviendo = ind >= 2 or (ind >= 1 and self._ind_prev >= 1)
        arranca_blanca = blanca or self._blanca_prev
        self._ind_prev = ind
        self._blanca_prev = blanca
        if moviendo:
            # Vuelve el movimiento tras un reposo corto y lo que arranca es la blanca: es
            # otro tiro (el jugador esperaba junto a ella). Se cierra el reposo anterior
            # aunque no llegara a ASENTAR_S. Si arranca otra bola (una que se arrastraba y
            # cae en la tronera), es el mismo tiro.
            quieto = self.prev.t - self._quieto_desde if self._quieto_desde is not None else 0.0
            if self._pendiente and self._quieto_desde is not None and (
                    quieto >= ASENTAR_S or (quieto >= REPOSO_MIN_S and arranca_blanca)):
                sin_ver = [b for b in self.mapa if b.t_vista <= (self._mov_inicio or -1e9)]
                eventos += self._confirmar(self.prev, forzado=bool(sin_ver))
            if self._mov_inicio is None:
                self._mov_inicio = self.prev.t
            self._pendiente = True
            self._rodaron = True
            self._quieto_desde = None
        else:
            if self._quieto_desde is None:
                self._quieto_desde = obs.t
            self._actualizar_mapa(obs)
            estable = (obs.t - self._t_cambio_mapa >= ESTABLE_S
                       and not any(len(c.vistas) >= 2 for c in self._candidatas))
            if self._pendiente and obs.t - self._quieto_desde >= ASENTAR_S:
                sin_ver = [b for b in self.mapa if b.t_vista <= (self._mov_inicio or -1e9)]
                if not sin_ver and estable:
                    eventos += self._confirmar(obs)
                elif obs.t - self._quieto_desde >= ESPERA_MAX_S:
                    eventos += self._confirmar(obs, forzado=True)
            elif (not self._pendiente and self._por_confirmar is not None and estable
                  and obs.t - self._t_estado >= CONFIRMAR_S):
                # Mismo reposo, unos segundos después: segundo estado para confirmar el tiro
                eventos += self._resolver(self._estado(obs, tanteo=True), misma_quietud=True)
                self.estado = self._estado(obs)
                self._obs_estado = obs
        self.prev = obs
        return eventos

    def _ver_blanca(self, obs: Observacion) -> None:
        """Blanca en la mesa: algo blanco suelto en el mismo sitio BLANCA_LECTURAS seguidas.
        Una lectura suelta es a menudo la blanca (o un reflejo) en la mano de alguien."""
        sitios = []
        for b in obs.bolas:
            if _es_blanca(b) and _suelta(b):
                previas = [n for x, y, n in self._blanca_quieta if np.hypot(b.x - x, b.y - y) <= QUIETA_PX]
                sitios.append((b.x, b.y, max(previas, default=0) + 1))
        self._blanca_quieta = sitios
        self._blanca_vista |= any(n >= BLANCA_LECTURAS for _, _, n in sitios)

    # -- mapa ----------------------------------------------------------------------------
    def _actualizar_mapa(self, obs: Observacion) -> None:
        libres = list(range(len(obs.bolas)))
        if self.mapa and obs.bolas:
            from scipy.optimize import linear_sum_assignment
            pm = np.array([(m.x, m.y) for m in self.mapa])
            po = np.array([(b.x, b.y) for b in obs.bolas])
            d = np.hypot(pm[:, None, 0] - po[None, :, 0], pm[:, None, 1] - po[None, :, 1])
            filas, cols = linear_sum_assignment(d)
            vistas = set()
            for f, c in zip(filas, cols):
                if d[f, c] <= EMPAREJAR_PX:
                    m, b = self.mapa[f], obs.bolas[c]
                    m.x, m.y, m.t_vista, m.faltas = b.x, b.y, obs.t, 0
                    m.vistas = (m.vistas + [b])[-20:]
                    vistas.add(f)
                    libres.remove(c)
        else:
            vistas = set()
        quedan = []
        for i, m in enumerate(self.mapa):
            if i not in vistas and not obs.tapado_en(m.x, m.y):
                m.faltas += 1
                if m.faltas >= FALTAS_BORRAR:
                    self._cambio_mapa(obs.t)
                    continue
            quedan.append(m)
        self.mapa = quedan
        # Bolas nuevas: primero candidatas; entran en el mapa al verse ALTA_VISTAS veces
        # seguidas en el mismo sitio y sin nada tapando cerca. Lo que sale en el borde de
        # un brazo o en un taco (aunque estén quietos apuntando) no llega a entrar.
        candidatas = []
        for c in libres:
            b = obs.bolas[c]
            # Limpia: nada tapando cerca, o bola suelta con un anillo de tapete alrededor
            # (fuera ~0): eso no es el borde de un brazo aunque haya una mano a un palmo.
            aislada = (b.extra.get("grupo", 1) == 1 and b.extra.get("fuera", 1.0) <= AISLADA_FUERA
                       and b.extra.get("lleno", 0.0) >= 0.9)
            # Donde ya se sabía que había una bola: es ella, que un taco al apuntar escondía
            limpia = int(aislada or not obs.tapado_cerca(b.x, b.y, RADIO * 2) or self._conocida(b))
            previa = min(self._candidatas, key=lambda m: (m.x - b.x) ** 2 + (m.y - b.y) ** 2, default=None)
            if previa is not None and np.hypot(previa.x - b.x, previa.y - b.y) <= EMPAREJAR_PX:
                self._candidatas.remove(previa)
                previa.x, previa.y, previa.t_vista = b.x, b.y, obs.t
                previa.vistas.append(b)
                previa.limpias += limpia
                if previa.limpias >= ALTA_VISTAS:
                    self.mapa.append(previa)
                    self._cambio_mapa(obs.t)
                else:
                    candidatas.append(previa)
            else:
                candidatas.append(_BolaMapa(x=b.x, y=b.y, t_alta=obs.t, t_vista=obs.t, vistas=[b],
                                            limpias=limpia))
        self._candidatas = candidatas

    def _conocida(self, b: Bola) -> bool:
        """¿Había una bola justo ahí en el último estado?"""
        return self.estado is not None and any(
            np.hypot(b.x - x, b.y - y) <= EMPAREJAR_PX for x, y in self.estado.bolas.values())

    def _cambio_mapa(self, t: float) -> None:
        """El mapa ganó o perdió una bola. Sin movimiento de bolas sueltas también hay que
        revisar el estado: blanca colocada a mano, triángulo montado, bolas recogidas."""
        self._t_cambio_mapa = t
        if not self._pendiente:
            self._pendiente = True
            self._mov_inicio = t

    # -- estados -------------------------------------------------------------------------
    def _numerar(self, tanteo: bool = False) -> dict[int, tuple[float, float]]:
        """Números de las bolas del mapa. tanteo=True: con las metidas del tiro pendiente
        también en juego (para ver si vuelven) y sin tocar la memoria de sobrantes."""
        bolas = [m.rasgos() for m in self.mapa if m.faltas == 0 or m.t_vista >= (self._quieto_desde or 0)]
        previas = self.estado.bolas if self.estado and not self.estado.montaje else None
        provisionales = set(self._por_confirmar.metidas) if (tanteo and self._por_confirmar) else set()
        numeros = sorted(self.en_juego | provisionales | {0} if self.fase == "juego" else self.todas)
        asignar_numeros(bolas, numeros, previas)
        if self.fase == "juego":
            # Una bola que no se parece a ningún número en juego y sí, claramente, a uno dado
            # por metido: aquella "metida" no lo era. Sin esto, la 5 perdida acaba numerada
            # como 15, la 15 como 0, y el error se arrastra toda la partida.
            vuelven = set()
            for b in bolas:
                if b.extra.get("suelta", 0) < 0.5 or b.numero is not None and coste(b, b.numero) < NO_ENCAJA:
                    continue
                mejor = min(self.todas - {0}, key=lambda n: coste(b, n))
                alternativa = min((coste(b, n) for n in numeros if n != 0), default=1e9)
                if (mejor not in numeros and coste(b, mejor) <= ENCAJA
                        and alternativa - coste(b, mejor) >= ENCAJA):
                    vuelven.add(mejor)
            if vuelven:
                numeros = sorted(set(numeros) | vuelven)
                if not tanteo:
                    self.en_juego |= vuelven
                asignar_numeros(bolas, numeros, previas)
        sobran = [b for b in bolas if b.numero is None]
        if sobran and len(numeros) < len(self.todas):
            # Más bolas que números en juego: o alguna "metida" no lo estaba, o es basura de
            # un instante (brazo, reflejo). Solo se le devuelve un número metido si sigue en
            # el mismo sitio en dos estados seguidos.
            confirmadas = [b for b in sobran
                           if any(np.hypot(b.x - x, b.y - y) <= MOVIDA_PX * 1.5 for x, y in self._sobrantes)
                           and b.extra.get("suelta", 0) >= 0.5]
            if not tanteo:
                self._sobrantes = [(b.x, b.y) for b in sobran]
            # Basura junto a una mano sale en racimo; una bola mal dada por metida, sola
            if 0 < len(confirmadas) <= RESUCITAR_MAX:
                asignar_numeros(bolas, sorted(self.todas), previas)
        elif not tanteo:
            self._sobrantes = []
        return {b.numero: (b.x, b.y) for b in bolas if b.numero is not None}

    def _confirmar(self, obs: Observacion, forzado: bool = False) -> list[Evento]:
        t_ini = self._mov_inicio if self._mov_inicio is not None else obs.t
        rodaron = self._rodaron
        self._pendiente = False
        self._rodaron = False
        blanca_vista, self._blanca_vista = self._blanca_vista, False
        self._mov_inicio = None
        previos = []
        if self._por_confirmar is not None:
            # Primero se resuelve el tiro pendiente (¿vuelve alguna "metida"?); luego se
            # numera sin las que no volvieron, para que ninguna bola herede su número.
            previos = self._resolver(self._estado(obs, tanteo=True), misma_quietud=not rodaron)
        nuevo = self._estado(obs)
        anterior = self.estado
        if (self.fase == "preparacion" and anterior is not None and anterior.montaje and not nuevo.montaje
                and self._sin_sacar(anterior, rodaron)):
            return previos     # al apuntar, una mano o el taco no dejan ver bien el montaje
        self.estado = nuevo
        self._obs_estado = obs
        self._t_estado = obs.t
        fase_antes, modalidad_antes = self.fase, self.modalidad
        evs = self._comparar(anterior, nuevo, t_ini, rodaron, forzado, blanca_vista)
        if nuevo.montaje and (fase_antes == "juego" or modalidad_antes != self.modalidad):
            # Se numeró con las bolas en juego de la partida anterior (a veces solo la
            # blanca) o con las de la otra modalidad; el montaje las lleva todas.
            self.estado = self._estado(obs)
        for e in evs:
            if e.tipo == "tiro":
                self._por_confirmar = e   # se emite al confirmarlo con el siguiente estado
        return previos + [e for e in evs if e.tipo != "tiro"]

    def _sin_sacar(self, anterior: EstadoMesa, rodaron: bool) -> bool:
        """¿Están la blanca y casi todo el montaje donde estaban? (Tapada cuenta: el mapa la
        conserva.) Un saque flojo puede mover pocas bolas, pero la blanca siempre."""
        def sigue(p: tuple[float, float]) -> bool:
            return any(np.hypot(m.x - p[0], m.y - p[1]) <= RADIO for m in self.mapa)

        resto = [p for n, p in anterior.bolas.items() if n != 0]
        blanca = sigue(anterior.bolas[0]) if 0 in anterior.bolas else not rodaron
        return blanca and sum(map(sigue, resto)) >= SIGUE_MONTADO * len(resto)

    def _estado(self, obs: Observacion, tanteo: bool = False) -> EstadoMesa:
        bolas = self._numerar(tanteo)
        mini = None
        if obs.mini is not None:
            mini = cv2.imdecode(np.frombuffer(obs.mini, np.uint8), cv2.IMREAD_COLOR)
        # Montaje con todas las bolas del mapa (numeradas o no): tras una partida sin 8
        # vista, las 15 del triángulo no caben en los números en juego.
        return EstadoMesa(t=obs.t, bolas=bolas, montaje=montaje([(m.x, m.y) for m in self.mapa]),
                          miniatura=mini)

    def _resolver(self, conf: EstadoMesa, misma_quietud: bool) -> list[Evento]:
        """Confirma el tiro pendiente con un segundo estado: una "metida" que sigue en la
        mesa no lo estaba (tapada o mal vista al cerrar el tiro). La blanca sí puede volver
        legítimamente (bola en mano): solo se corrige si reaparece en el mismo reposo en un
        sitio que al cerrar el tiro estaba tapado."""
        ev, self._por_confirmar = self._por_confirmar, None
        if ev is None:
            return []
        vuelven = [n for n in ev.metidas if n != 0 and n in conf.numeros]
        # La misma bola, sin moverse, que ahora parece otro número: no ha vuelto nadie
        vuelven = [n for n in vuelven
                   if not any(m not in conf.numeros and np.hypot(*np.subtract(conf.bolas[n], p)) <= MOVIDA_PX
                              for m, p in ev.despues.bolas.items())]
        if not misma_quietud:
            # Tras otro tiro las bolas se han movido y los números pueden cruzarse (7 roja
            # oscura ↔ 11 rayada roja): solo vuelve si está donde estaba antes del tiro
            # pendiente (tapada al cerrarlo, sin moverse).
            vuelven = [n for n in vuelven if n in ev.antes.bolas
                       and np.hypot(*np.subtract(conf.bolas[n], ev.antes.bolas[n])) <= RADIO * 2]
        if 0 in ev.metidas and 0 in conf.numeros and (
                (misma_quietud and self._obs_estado is not None
                 and self._obs_estado.tapado_cerca(*conf.bolas[0], RADIO))
                # Sigue exactamente donde estaba: nadie la recoloca con esa puntería
                or (0 in ev.antes.bolas and np.hypot(*np.subtract(conf.bolas[0], ev.antes.bolas[0])) <= MOVIDA_PX)):
            vuelven.append(0)
        if vuelven:
            ev.metidas = [n for n in ev.metidas if n not in vuelven]
            ev.corregidas = sorted(vuelven)
            self.en_juego |= set(vuelven)
            if self.final in vuelven and self.fase == "fin":
                self.fase = "juego"
            if vuelven == [0] and not ev.metidas and not ev.movidas and not ev.saque:
                return []   # la blanca no se había movido: no hubo tiro
        return [ev]

    def _comparar(self, anterior: EstadoMesa | None, nuevo: EstadoMesa, t_ini: float,
                  rodaron: bool, forzado: bool, blanca_vista: bool = True) -> list[Evento]:
        if anterior is None:
            if nuevo.montaje:
                self._preparar(nuevo.montaje)
            else:
                self.fase = "juego"
                self.en_juego = nuevo.numeros | {0}
            return []

        movidas = sorted(n for n in nuevo.numeros & anterior.numeros
                         if np.hypot(*np.subtract(nuevo.bolas[n], anterior.bolas[n])) > MOVIDA_PX)
        desaparecidas = sorted(anterior.numeros - nuevo.numeros)
        aparecidas = sorted(nuevo.numeros - anterior.numeros)
        # Un montaje es noticia aunque no cambie ninguna bola numerada: con la cámara recién
        # encendida, los números en juego son solo los pocos que había a la vista.
        if not movidas and not desaparecidas and not aparecidas and not nuevo.montaje:
            return []

        def ev(tipo: str, **kw) -> Evento:
            return Evento(tipo, t_ini, nuevo.t, movidas=movidas, aparecidas=aparecidas,
                          antes=anterior, despues=nuevo, forzado=forzado, modalidad=self.modalidad, **kw)

        if nuevo.montaje:
            nueva = self.fase != "preparacion"
            self._preparar(nuevo.montaje)
            return [ev("nueva_partida")] if nueva else []
        if self.fase == "preparacion":
            if anterior.montaje:
                # Saque: se deshace el montaje. Metidas = todas menos las que quedan.
                metidas = sorted(self.todas - nuevo.numeros)
                # Un saque mueve la blanca y abre el montaje; recolocarlo a mano mueve
                # dos o tres bolas y tapa otras. Las bolas apiñadas del montaje a menudo
                # no se identifican una a una: tras el saque salen como aparecidas.
                blanca_saque = 0 in movidas or 0 in metidas or 0 in aparecidas
                abiertas = len([n for n in movidas + aparecidas if n != 0])
                if (len(metidas) > METIDAS_MAX_SAQUE or not rodaron or not blanca_saque
                        or abiertas < SAQUE_MIN_MOVIDAS):
                    return [ev("preparacion", metidas=metidas)]
                self.fase = "juego"
                self.en_juego = set(self.todas)
                self._entran(metidas, anterior)
                return [ev("tiro", metidas=metidas, saque=True)]
            return [ev("preparacion")]
        if self.fase == "juego":
            if aparecidas and set(aparecidas) <= self._a_mano and not movidas and not desaparecidas:
                return [ev("colocacion")]   # bola en mano: blanca colocada, aún sin tirar
            blanca = 0 in movidas or 0 in desaparecidas or 0 in aparecidas
            metidas = [n for n in desaparecidas if n in self.en_juego]
            # Bolas que se dieron por metidas y vuelven a verse: no lo estaban
            self.en_juego |= {n for n in aparecidas if n != 0}
            # Con la blanca fuera de la mesa (bola en mano) nadie puede tirar: si se mueven
            # bolas es que las están apartando a mano (p. ej. para quitar la plantilla).
            sin_blanca = 0 not in anterior.numeros and 0 not in nuevo.numeros and not blanca_vista
            if (not blanca and not metidas) or not rodaron or sin_blanca:
                # Sin bolas rodando (solo cambios bajo manos) o sin blanca: alguien ha tocado
                # o recogido bolas a mano, no es un tiro. Las que desaparecen así no cuentan.
                return [ev("ajuste")]
            if movidas == [0] and not desaparecidas and (ev("tiro").recorrido_blanca or 0) <= RETOQUE_PX:
                return [ev("ajuste")]
            if len(metidas) > METIDAS_MAX_TIRO:
                # Imposible en un tiro: se han perdido de vista. No se dan por metidas;
                # si de verdad entraron, simplemente no volverán a aparecer.
                return [ev("dudoso", metidas=metidas)]
            self._entran(metidas, anterior)
            return [ev("tiro", metidas=metidas)]
        # Fin de partida: se recogen bolas hasta el próximo montaje. Si la que la acabó vuelve
        # a verse donde estaba, no había entrado (estaba tapada o mal vista): sigue la partida.
        ahora, antes = nuevo.bolas.get(self.final), self._ultima_final
        if ahora is not None and antes is not None and np.hypot(*np.subtract(ahora, antes)) <= REANUDAR_PX:
            self.fase = "juego"
            self.en_juego = nuevo.numeros | {0}
            return [ev("reanudada")]
        return []

    def _preparar(self, modalidad: str) -> None:
        self.fase, self.modalidad = "preparacion", modalidad
        self.en_juego = self.todas

    @property
    def _a_mano(self) -> set[int]:
        """Bolas que se colocan a mano con la partida en marcha: la blanca y, en bola 9, la 9
        metida con falta, que vuelve a la mesa."""
        return {0} if self.modalidad == "bola8" else {0, 9}

    def _entran(self, metidas: list[int], anterior: EstadoMesa) -> None:
        self.en_juego = (self.en_juego - set(metidas)) | {0}
        if self.final not in metidas:
            return
        self._ultima_final = anterior.bolas.get(self.final)
        if self.modalidad == "bola9" and 0 in metidas:
            self.en_juego |= {9}     # la 9 con la blanca es falta: vuelve a la mesa
        else:
            self.fase = "fin"
