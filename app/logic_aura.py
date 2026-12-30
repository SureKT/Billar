"""Aura: puntos por diversión, aparte de las estadísticas serias.

La da complicarse la vida y que salga bien: meter una bola teniendo otra mucho más fácil, o la misma
a banda teniendo el directo. Un tiro difícil sin alternativa no es aura, es lo que tocaba. Alrededor van unos pocos extras y las faltas,
que la quitan.

Todo lo que se puede ajustar está en las constantes de aquí debajo. No se guarda nada: al
cambiarlas, las partidas ya jugadas se recalculan solas.
"""
import json
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from app.logic_fin import MotivoFin
from app.logic_juego import LISAS, RAYADAS, PartidaJugada, TiroMedido, medir_tiros, visitas
from app.logic_punteria import directos, facilidad, probabilidad
from app.models import Turno

# ── Tiros ─────────────────────────────────────────────────────────────────────
TIRO = 1000            # por meter una que no entra nunca teniendo una que entra siempre
VENTAJA_MIN = 0.15     # diferencia de probabilidad desde la que el tiro es innecesario
# Topes: sin tiro directo la fórmula dice «imposible», pero pudo ser a banda, combinación o suerte
PROB_MIN = 0.20
PROB_COMBINACION = 0.40    # la blanca tocó antes otra bola: no se distingue de la chiripa
# A banda, sumando las de la blanca antes de tocar la bola y las de la bola antes de entrar
PROB_BANDAS = (0.10, 0.05, 0.02)   # lo que entra con 1, 2 y 3 o más (a ojo)
BANDA = 150                # además, por cada una, si había un directo mejor

# ── Extras ────────────────────────────────────────────────────────────────────
RACHA_MIN, RACHA, RACHA_EXTRA = 4, 100, 50     # bolas en una visita; puntos; por cada una más
GOLDEN_BREAK = 500
REMONTADA_BOLAS, REMONTADA = 4, 300            # ganar tras ir así de bolas por detrás (bola 8)

# ── Lo que quita ──────────────────────────────────────────────────────────────
FALTA = -50
PERDER_POR_FALTA = -300    # 8 ilegal, tres faltas seguidas, tronera incorrecta

TITULOS = [(10_000, "Aura infinita"), (5_000, "Leyenda"), (2_000, "Protagonista"), (500, "Secundario")]
TITULO_MINIMO = "NPC"


def titulo(puntos: int) -> str:
    return next((nombre for minimo, nombre in TITULOS if puntos >= minimo), TITULO_MINIMO)


@dataclass
class Aura:
    jugador_id: int
    motivo: str
    puntos: int
    turno: Optional[int] = None      # número del turno
    tiro_id: Optional[int] = None    # solo en los tiros
    bola: Optional[int] = None
    bandas: int = 0


def _tiro_innecesario(m: TiroMedido, modalidad: str) -> Optional[Aura]:
    """Compara la bola que entró con la más fácil que tenía. Con la curva de partida y no con la
    que se reajusta: si no, el aura de una partida ya jugada cambiaría con cada tiro nuevo."""
    if not m.metio or m.turno.falta_id is not None:
        return None

    def prob(bola: int) -> float:
        return probabilidad(facilidad(m.tiro.antes_json, (bola,)))

    metidas = [b for b in m.turno.bolas_metidas if b in m.legales]
    toca = m.tiro.toca if m.tiro.toca_segura else None
    if toca in metidas:
        metidas = [toca]           # las demás cayeron de paso
    if len(metidas) == 1 and toca in (None, metidas[0]) and (metidas[0] in m.tiro.entradas or m.tiro.bandas_blanca):
        return _por_ruta(m, metidas[0])
    if metidas:
        # Entre varias, la más fácil: ante la duda, sin aura de regalo
        bola = max(metidas, key=prob)
        p = max(prob(bola), PROB_MIN)
        if toca is not None and toca != bola:
            p = max(p, PROB_COMBINACION)
    elif modalidad == "bola9":     # entró otra tocando antes la más baja
        bola, p = max(b for b in m.turno.bolas_metidas if b), PROB_COMBINACION
    else:
        return None
    ventaja = max(prob(b) for b in m.legales) - p
    if ventaja < VENTAJA_MIN:
        return None
    return Aura(m.turno.jugador_id, "Tiro innecesario", round(TIRO * ventaja / 10) * 10,
                m.turno.numero, m.tiro.id, bola)


def _por_ruta(m: TiroMedido, bola: int) -> Optional[Aura]:
    """Se vio por dónde entró o que fue a banda: se compara ese tiro con el directo más fácil, aunque sea a la misma
    bola. Tronera a tronera en los dos lados: juntar las de una bola la haría parecer más fácil."""
    en_bola, tronera = m.tiro.entradas.get(bola, (0, None))
    bandas = en_bola + (m.tiro.bandas_blanca or 0)
    prob = {tiro: probabilidad(f) for tiro, f in directos(m.tiro.antes_json, m.legales).items()}
    if bandas:
        p = PROB_BANDAS[min(bandas, len(PROB_BANDAS)) - 1]
    else:
        p = max(prob.get((bola, tronera), 0), PROB_MIN)
    ventaja = max(prob.values(), default=0) - p
    if ventaja < VENTAJA_MIN:
        return None
    return Aura(m.turno.jugador_id, "Tiro innecesario", round(TIRO * ventaja / 10) * 10 + BANDA * bandas,
                m.turno.numero, m.tiro.id, bola, bandas)


def _remontada(pj: PartidaJugada) -> bool:
    """¿El ganador llegó a tener REMONTADA_BOLAS pendientes más que el rival?"""
    p = pj.partida
    if p.modalidad != "bola8" or not p.equipo1_grupo or not p.equipo2_grupo:
        return False
    gana = p.equipo1_grupo if p.ganador_equipo == 1 else p.equipo2_grupo
    suyas, rivales = (LISAS, RAYADAS) if gana == "lisas" else (RAYADAS, LISAS)
    detras = 0
    for t in pj.turnos:
        detras += sum((b in rivales) - (b in suyas) for b in t.bolas_metidas)
        if detras >= REMONTADA_BOLAS:
            return True
    return False


def calcular_aura(pj: PartidaJugada, faltas: dict[int, str],
                  cierre: Optional[tuple[Turno, MotivoFin]]) -> list[Aura]:
    """Todo lo que dio y quitó aura en una partida terminada. Vacío si no la grabó la cámara:
    sin tiros solo contarían las faltas, y las partidas viejas dejarían a todos en negativo."""
    if not any(json.loads(t.antes_json or "{}") for t in pj.tiros):
        return []
    res = [a for m in medir_tiros(pj, faltas) if (a := _tiro_innecesario(m, pj.partida.modalidad))]

    for v in visitas(pj):
        if v and v[1] >= RACHA_MIN:
            res.append(Aura(v[0], f"Racha de {v[1]}", RACHA + RACHA_EXTRA * (v[1] - RACHA_MIN)))

    res += [Aura(t.jugador_id, "Falta", FALTA, t.numero) for t in pj.turnos if t.falta_id is not None]

    if cierre:
        turno, motivo = cierre
        if motivo.por_falta:
            res.append(Aura(turno.jugador_id, motivo.texto, PERDER_POR_FALTA, turno.numero))
        else:
            if motivo.texto == "Golden Break":
                res.append(Aura(turno.jugador_id, motivo.texto, GOLDEN_BREAK, turno.numero))
            if _remontada(pj):
                res += [Aura(j, "Remontada", REMONTADA) for j, equipo in pj.equipos.items()
                        if equipo == pj.partida.ganador_equipo]
    return res


def ranking(partidas: list[tuple[int, list[int], list[Aura]]]) -> list[dict]:
    """(partida_id, jugadores, aura) de cada partida → un resumen por jugador, de más a menos."""
    puntos, jugadas, mejor = defaultdict(int), defaultdict(int), {}
    for partida_id, jugadores, auras in partidas:
        for j in jugadores:
            jugadas[j] += 1
        for a in auras:
            puntos[a.jugador_id] += a.puntos
            if a.tiro_id and (a.jugador_id not in mejor or a.puntos > mejor[a.jugador_id]["puntos"]):
                mejor[a.jugador_id] = {"partida_id": partida_id, "tiro_id": a.tiro_id, "turno": a.turno,
                                       "bola": a.bola, "bandas": a.bandas, "puntos": a.puntos}
    return sorted(({"jugador_id": j, "puntos": puntos[j], "titulo": titulo(puntos[j]), "partidas": n,
                    "mejor_tiro": mejor.get(j)} for j, n in jugadas.items()),
                  key=lambda r: -r["puntos"])
