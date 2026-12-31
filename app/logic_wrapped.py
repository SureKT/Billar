"""El Wrapped: el año de cada jugador y del grupo, para enseñarlo como historias.

Solo cuentan las partidas terminadas del año. No se guarda nada: corregir una partida corrige
también el resumen.
"""
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Optional

from app.logic_fin import MotivoFin
from app.logic_juego import BOLA9, PartidaJugada, bolas_propias, visitas
from app.models import Turno

MIN_CRUCES = 3        # partidas contra alguien para que signifiquen algo (por parejas se juega poco: vale una)
MIN_PERSONAJE = 5     # partidas para ganarse un personaje
HUECO_NOCHE = timedelta(hours=4)     # el mismo que separa sesiones en frontend/src/utils/sesiones.js
# Una partida más larga se quedó abierta: contarla inflaría las horas de mesa
DURACION_MAX = timedelta(hours=2)
BLANCA = "Blanca dentro (Scratch)"


def limites(anio: int) -> tuple[datetime, datetime]:
    """El año en hora de Madrid, que en Nochevieja va una hora por delante de UTC."""
    return datetime(anio - 1, 12, 31, 23), datetime(anio, 12, 31, 23)


# ── Cuentas ───────────────────────────────────────────────────────────────────

@dataclass
class Cruce:
    jugador_id: int
    ganadas: int = 0
    jugadas: int = 0

    @property
    def balance(self) -> int:
        return 2 * self.ganadas - self.jugadas


@dataclass
class Marca:
    """Un récord y la partida en que se hizo (en una racha, la última)."""
    valor: int
    partida_id: int
    fecha: datetime


@dataclass
class Cuenta:
    jugador_id: int
    partidas: int = 0
    victorias: int = 0
    duracion: timedelta = timedelta()
    noches: set[int] = field(default_factory=set)
    turnos: int = 0
    con_bola: int = 0                 # turnos en los que metió alguna suya
    bolas: int = 0
    faltas: Counter = field(default_factory=Counter)     # por nombre
    con_falta: int = 0
    perdidas_8: int = 0
    saques: int = 0
    saques_con_bola: int = 0
    encajadas: list[int] = field(default_factory=list)   # lo que saca el rival en la visita siguiente
    racha: Optional[Marca] = None
    visita: Optional[Marca] = None    # más bolas seguidas sin soltar la mesa
    rivales: dict[int, Cruce] = field(default_factory=dict)
    parejas: dict[int, Cruce] = field(default_factory=dict)


def duracion(pj: PartidaJugada) -> timedelta:
    p = pj.partida
    d = p.fecha_fin - p.fecha if p.fecha_fin else timedelta()
    return d if timedelta() < d <= DURACION_MAX else timedelta()


def noches(partidas: list[PartidaJugada]) -> list[list[PartidaJugada]]:
    """Partidas seguidas, sin huecos largos entre una y otra."""
    res, fin = [], None
    for pj in partidas:
        if fin is None or pj.partida.fecha - fin >= HUECO_NOCHE:
            res.append([])
        res[-1].append(pj)
        fin = pj.partida.fecha_fin or pj.partida.fecha
    return res


def _mejor_visita(pj: PartidaJugada, jugador: int, gano: bool) -> int:
    """Como `max_bolas_seguidas` en servicios/jugadores.py, para que las dos cifras coincidan."""
    mejor = racha = 0
    for t in pj.turnos:
        if t.jugador_id != jugador:
            continue
        racha += bolas_propias(t.bolas_metidas, pj.partida.modalidad, pj.grupo(jugador), gano)
        mejor = max(mejor, racha)
        if not t.repite:
            racha = 0
    return mejor


def contar(partidas: list[PartidaJugada], faltas: dict[int, str],
           fin: dict[int, tuple[Turno, MotivoFin]]) -> dict[int, Cuenta]:
    """`partidas`, terminadas y en el orden en que se jugaron."""
    cuentas: dict[int, Cuenta] = {}
    seguidas: Counter = Counter()
    for n, noche in enumerate(noches(partidas)):
        for pj in noche:
            p = pj.partida
            for j, equipo in pj.equipos.items():
                c = cuentas.setdefault(j, Cuenta(j))
                gano = equipo == p.ganador_equipo
                c.partidas += 1
                c.victorias += gano
                c.duracion += duracion(pj)
                c.noches.add(n)
                seguidas[j] = seguidas[j] + 1 if gano else 0
                if gano and (c.racha is None or seguidas[j] > c.racha.valor):
                    c.racha = Marca(seguidas[j], p.id, p.fecha)
                for otro, su_equipo in pj.equipos.items():
                    if otro != j:
                        cruces = c.parejas if su_equipo == equipo else c.rivales
                        cruce = cruces.setdefault(otro, Cruce(otro))
                        cruce.jugadas += 1
                        cruce.ganadas += gano
                bolas = _mejor_visita(pj, j, gano)
                if bolas and (c.visita is None or bolas > c.visita.valor):
                    c.visita = Marca(bolas, p.id, p.fecha)

            for t in pj.turnos:
                c = cuentas.get(t.jugador_id)
                if c is None:
                    continue
                metidas = sum(1 for b in t.bolas_metidas if b)
                c.bolas += metidas
                if t.numero == 1:
                    c.saques += 1
                    c.saques_con_bola += metidas > 0
                else:
                    gano = pj.equipos[t.jugador_id] == p.ganador_equipo
                    c.turnos += 1
                    c.con_bola += bolas_propias(t.bolas_metidas, p.modalidad, pj.grupo(t.jugador_id), gano) > 0
                if t.falta_id is not None:
                    c.con_falta += 1
                    nombres = {faltas.get(f) for f in t.faltas_ids or [t.falta_id]}
                    # «Tres faltas consecutivas» es la consecuencia, no lo que se hizo mal
                    c.faltas.update(nombres - {None, "Tres faltas consecutivas"})

            vs = visitas(pj)
            for v, siguiente in zip(vs, vs[1:]):
                if v and siguiente and v[0] in cuentas:
                    cuentas[v[0]].encajadas.append(siguiente[1])

            turno, motivo = fin.get(p.id, (None, None))
            if motivo and motivo.texto == "Bola 8 ilegal" and turno.jugador_id in cuentas:
                cuentas[turno.jugador_id].perdidas_8 += 1
    return cuentas


# ── Tu gente ──────────────────────────────────────────────────────────────────

def victima(c: Cuenta) -> Optional[Cruce]:
    """A quien más partidas le saca de ventaja. None si no le va ganando a nadie."""
    return max((r for r in c.rivales.values() if r.jugadas >= MIN_CRUCES and r.balance > 0),
               key=lambda r: (r.balance, r.ganadas), default=None)


def bestia_negra(c: Cuenta) -> Optional[Cruce]:
    return min((r for r in c.rivales.values() if r.jugadas >= MIN_CRUCES and r.balance < 0),
               key=lambda r: (r.balance, r.ganadas), default=None)


def mejor_pareja(c: Cuenta) -> Optional[Cruce]:
    """Con quien más gana, si ganan más que pierden. El +1/+2 evita que
    1 de 1 valga más que 9 de 10."""
    return max((r for r in c.parejas.values() if r.balance > 0),
               key=lambda r: ((r.ganadas + 1) / (r.jugadas + 2), r.jugadas), default=None)


# ── Personajes ────────────────────────────────────────────────────────────────

def _pct(x: float) -> str:
    return f"{round(100 * x)} %"


def _dec(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _tasa(a: Callable[[Cuenta], float], b: Callable[[Cuenta], float]) -> Callable[[Cuenta], Optional[float]]:
    return lambda c: a(c) / b(c) if b(c) else None


@dataclass
class Tipo:
    titulo: str
    emoji: str
    medida: Callable[[Cuenta], Optional[float]]
    frase: Callable[[float, float], str]    # (lo suyo, la media del grupo)
    signo: int = 1                          # −1: destaca quien menos tiene


TIPOS = [
    Tipo("El Francotirador", "🎯", _tasa(lambda c: c.con_bola, lambda c: c.turnos),
         lambda x, m: f"Metes en el {_pct(x)} de tus tiros. La media del grupo es el {_pct(m)}."),
    Tipo("El Kamikaze", "💥", _tasa(lambda c: c.con_falta, lambda c: c.turnos + c.saques),
         lambda x, m: f"Haces falta en el {_pct(x)} de tus tiros. La media del grupo es el {_pct(m)}."),
    Tipo("El Muro", "🧱", lambda c: statistics.fmean(c.encajadas) if c.encajadas else None,
         lambda x, m: f"Después de ti, el rival solo mete {_dec(x)} bolas por visita. Lo normal son {_dec(m)}.", -1),
    Tipo("El Rompedor", "🔨", _tasa(lambda c: c.saques_con_bola, lambda c: c.saques if c.saques >= 5 else 0),
         lambda x, m: f"Metes bola en el {_pct(x)} de tus saques. La media del grupo es el {_pct(m)}."),
    Tipo("El Fontanero", "🚰", _tasa(lambda c: c.faltas[BLANCA], lambda c: c.partidas),
         lambda x, m: f"Cuelas la blanca {_dec(x)} veces por partida. La media del grupo es {_dec(m)}."),
    Tipo("El Jefe", "👑", _tasa(lambda c: c.victorias, lambda c: c.partidas),
         lambda x, m: f"Ganas el {_pct(x)} de tus partidas. Alguien tiene que mandar aquí."),
    Tipo("El Incombustible", "🔋", lambda c: float(c.partidas),
         lambda x, m: f"{round(x)} partidas en un año. La media del grupo son {round(m)}."),
    Tipo("El Impaciente", "⏳", _tasa(lambda c: c.perdidas_8, lambda c: c.partidas),
         lambda x, m: f"Regalas con la 8 el {_pct(x)} de tus partidas. La media del grupo es el {_pct(m)}."),
]


@dataclass
class Personaje:
    titulo: str
    emoji: str
    frase: str


SIN_PERSONAJE = Personaje("El Misterioso", "🕶️", "Has jugado tan poco que nadie sabe aún de qué pie cojeas.")
DEL_MONTON = Personaje("El Equilibrista", "⚖️", "No destacas en nada y no fallas en nada. Eso también es un estilo.")


def personajes(cuentas: dict[int, Cuenta]) -> dict[int, Personaje]:
    """A cada uno el rasgo en que más se sale de la media, sin repetir título: se reparten
    empezando por el que más destaca."""
    juegan = [c for c in cuentas.values() if c.partidas >= MIN_PERSONAJE]
    opciones = []
    for orden, tipo in enumerate(TIPOS):
        valores = {c.jugador_id: v for c in juegan if (v := tipo.medida(c)) is not None}
        if len(valores) < 2 or not (desvio := statistics.pstdev(valores.values())):
            continue
        media = statistics.fmean(valores.values())
        opciones += [(-tipo.signo * (v - media) / desvio, orden, j, tipo.frase(v, media)) for j, v in valores.items()]

    res = {c.jugador_id: SIN_PERSONAJE for c in cuentas.values() if c.partidas < MIN_PERSONAJE}
    dados = set()
    for destaca, orden, j, frase in sorted(opciones):
        if destaca < 0 and j not in res and orden not in dados:
            res[j] = Personaje(TIPOS[orden].titulo, TIPOS[orden].emoji, frase)
            dados.add(orden)
    return {j: res.get(j, DEL_MONTON) for j in cuentas}


# ── El grupo ──────────────────────────────────────────────────────────────────

@dataclass
class Premio:
    titulo: str
    emoji: str
    jugadores: list[int]      # más de uno si empatan
    valor: str


def _n(x: int, uno: str, varios: str) -> str:
    return f"{x} {uno if x == 1 else varios}"


def premios(cuentas: dict[int, Cuenta]) -> list[Premio]:
    habituales = [c for c in cuentas.values() if c.partidas >= MIN_PERSONAJE]
    candidatos = [
        ("Quien manda", "👑", habituales, lambda c: c.victorias / c.partidas,
         lambda x: f"gana el {_pct(x)}"),
        ("Mejor racha", "🔥", cuentas.values(), lambda c: c.racha.valor if c.racha else 0,
         lambda x: _n(x, "victoria", "victorias seguidas")),
        ("Mejor turno", "🎱", cuentas.values(), lambda c: c.visita.valor if c.visita else 0,
         lambda x: _n(x, "bola", "bolas sin fallar")),
        ("No se va a casa", "🔋", cuentas.values(), lambda c: c.partidas,
         lambda x: _n(x, "partida", "partidas")),
        ("Peligro público", "💥", habituales, lambda c: c.con_falta / c.partidas,
         lambda x: f"{_dec(x)} faltas por partida"),
        ("Gafe de la 8", "😬", cuentas.values(), lambda c: c.perdidas_8,
         lambda x: _n(x, "partida regalada", "partidas regaladas")),
    ]
    res = []
    for titulo, emoji, quienes, medida, texto in candidatos:
        valores = {c.jugador_id: medida(c) for c in quienes}
        mejor = max(valores.values(), default=0)
        if mejor:
            res.append(Premio(titulo, emoji, [j for j, v in valores.items() if v == mejor], texto(mejor)))
    return res


def pique(cuentas: dict[int, Cuenta]) -> Optional[tuple[int, Cruce]]:
    """La pareja de rivales que más se ha cruzado: (quien va ganando, su cruce con el otro)."""
    return max(((j, r) for j, c in cuentas.items() for r in c.rivales.values() if r.jugadas >= MIN_CRUCES),
               key=lambda x: (x[1].jugadas, x[1].ganadas), default=None)
