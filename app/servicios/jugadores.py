"""
Servicio de jugadores: consultas y estadísticas compartidas por los adaptadores
(API REST en `app/routers/` y MCP en `app/mcp_server.py`).

No conoce HTTP ni MCP: recibe una sesión y devuelve modelos. Así ambos adaptadores dan
las mismas cifras sin importarse entre sí.
"""
from collections import Counter, defaultdict
from datetime import datetime
from typing import Optional

from pydantic import BaseModel
from sqlmodel import Session, select

from app.logic_juego import bolas_propias
from app.models import Falta, Jugador, Partida, PartidaJugador, Turno


class JugadorStats(BaseModel):
    id: int
    nombre: str
    partidas_jugadas: int
    partidas_ganadas: int
    partidas_jugadas_bola8: int
    partidas_ganadas_bola8: int
    partidas_jugadas_bola9: int
    partidas_ganadas_bola9: int
    bolas_metidas: int
    bolas_por_turno: float
    turnos_con_bola_en_mano: int
    bolas_metidas_con_bola_en_mano: int
    racha_actual: int  # positivo = racha ganadora, negativo = perdedora, 0 = sin partidas
    falta_frecuente_bola8_id: Optional[int] = None
    falta_frecuente_bola9_id: Optional[int] = None
    falta_frecuente_bola8_nombre: Optional[str] = None
    falta_frecuente_bola9_nombre: Optional[str] = None
    bolas_por_turno_reciente: Optional[float] = None  # últimas 5 partidas; None = sin datos
    color: Optional[str] = None
    activo: bool = True
    racha_mejor: int = 0          # best ever consecutive win streak
    duracion_promedio_min: Optional[float] = None  # avg finished-game duration in minutes
    break_bolas_media: float = 0.0     # media de bolas metidas en turnos numero==1
    break_con_bola_pct: float = 0.0    # % de breaks donde metió >=1 bola
    bolas_por_partida: float = 0.0     # bolas / partidas finalizadas con participación
    max_bolas_turno: int = 0           # máximo de bolas metidas en un único turno
    faltas_por_partida: float = 0.0    # faltas / partidas jugadas
    racha_peor: int = 0                # peor racha perdedora histórica (nº de derrotas seguidas)
    histograma_bolas_turno: list[int] = []  # [turnos con 0, 1, 2, 3, 4+ bolas (excl. blanca)]
    max_bolas_seguidas: int = 0        # máx bolas propias seguidas en una visita (incl. la de victoria si gana; runout = 8/9)


def listar_jugadores(session: Session, incluir_inactivos: bool = True) -> list[Jugador]:
    """Jugadores ordenados por nombre."""
    q = select(Jugador).order_by(Jugador.nombre)
    if not incluir_inactivos:
        q = q.where(Jugador.activo == True)  # noqa: E712
    return list(session.exec(q).all())


def calcular_stats(
    session: Session,
    jugador: Jugador,
    modalidad: Optional[str] = None,
    desde: Optional[datetime] = None,
    hasta: Optional[datetime] = None,
) -> JugadorStats:
    participaciones = session.exec(
        select(PartidaJugador).where(PartidaJugador.jugador_id == jugador.id)
    ).all()
    all_partida_ids = [p.partida_id for p in participaciones]

    # Filtro por modalidad y rango temporal — todo lo derivado (bolas, rachas,
    # breaks, duraciones) hereda el filtro porque se computa sobre estos ids
    def _pasa_filtro(p: Partida) -> bool:
        if modalidad and p.modalidad != modalidad:
            return False
        if desde and p.fecha < desde:
            return False
        if hasta and p.fecha > hasta:
            return False
        return True

    if modalidad or desde or hasta:
        partida_ids = [
            pid for pid in all_partida_ids
            if (p := session.get(Partida, pid)) and _pasa_filtro(p)
        ]
    else:
        partida_ids = all_partida_ids

    # Cargar todas las partidas una sola vez (evita N+1 repetidos)
    partida_map = {pid: session.get(Partida, pid) for pid in partida_ids}

    partidas_jugadas = len(partida_ids)
    partidas_ganadas = 0
    partidas_jugadas_bola8 = 0
    partidas_ganadas_bola8 = 0
    partidas_jugadas_bola9 = 0
    partidas_ganadas_bola9 = 0

    resultados = []  # (fecha, gano) para calcular racha
    for pid in partida_ids:
        partida = partida_map.get(pid)
        if not partida:
            continue
        # Conteo por modalidad (todas las partidas, no solo finalizadas)
        if partida.modalidad == "bola8":
            partidas_jugadas_bola8 += 1
        elif partida.modalidad == "bola9":
            partidas_jugadas_bola9 += 1
        pj = session.exec(
            select(PartidaJugador).where(
                PartidaJugador.partida_id == pid,
                PartidaJugador.jugador_id == jugador.id,
            )
        ).first()
        if partida.ganador_equipo and pj:
            gano = pj.equipo == partida.ganador_equipo
            if gano:
                partidas_ganadas += 1
                if partida.modalidad == "bola8":
                    partidas_ganadas_bola8 += 1
                elif partida.modalidad == "bola9":
                    partidas_ganadas_bola9 += 1
            resultados.append((partida.fecha, gano))

    # Racha: ordenar por fecha desc y contar consecutivos del mismo tipo
    resultados.sort(key=lambda x: x[0], reverse=True)
    racha = 0
    for _, gano in resultados:
        if racha == 0:
            racha = 1 if gano else -1
        elif (racha > 0) == gano:
            racha += 1 if gano else -1
        else:
            break

    # Best ever win streak (chronological order)
    racha_mejor = 0
    streak_temp = 0
    for _, gano in reversed(resultados):   # resultados sorted desc → reversed = asc
        if gano:
            streak_temp += 1
            racha_mejor = max(racha_mejor, streak_temp)
        else:
            streak_temp = 0

    # Peor racha perdedora histórica — simétrica a racha_mejor
    racha_peor = 0
    streak_perd = 0
    for _, gano in reversed(resultados):
        if not gano:
            streak_perd += 1
            racha_peor = max(racha_peor, streak_perd)
        else:
            streak_perd = 0

    # Average game duration (only finished games with fecha_fin)
    duraciones_min = []
    for pid in partida_ids:
        p = partida_map.get(pid)
        if p and p.fecha_fin:
            mins = (p.fecha_fin - p.fecha).total_seconds() / 60
            duraciones_min.append(mins)
    duracion_promedio_min = round(sum(duraciones_min) / len(duraciones_min), 1) if duraciones_min else None

    partida_ids_set = set(partida_ids)
    all_turnos = session.exec(select(Turno).where(Turno.jugador_id == jugador.id)).all()
    turnos = [t for t in all_turnos if t.partida_id in partida_ids_set]
    # Excluir bola blanca (0) de todos los conteos de bolas
    bolas_metidas = sum(sum(1 for b in t.bolas_metidas if b != 0) for t in turnos)
    turnos_bm = sum(1 for t in turnos if t.bola_en_mano)
    bolas_desde_bm = sum(sum(1 for b in t.bolas_metidas if b != 0) for t in turnos if t.bola_en_mano)

    # Falta más frecuente por modalidad (se construye sobre partidas ya cargadas)
    modalidad_por_partida = {}
    for pid in partida_ids:
        p = partida_map.get(pid)
        if p:
            modalidad_por_partida[pid] = p.modalidad

    falta_count: dict[str, Counter] = {"bola8": Counter(), "bola9": Counter()}
    for t in turnos:
        if t.falta_id:
            mod = modalidad_por_partida.get(t.partida_id)
            if mod in falta_count:
                falta_count[mod][t.falta_id] += 1

    def top_falta(mod: str) -> Optional[int]:
        c = falta_count[mod]
        return c.most_common(1)[0][0] if c else None

    def falta_nombre(fid: Optional[int]) -> Optional[str]:
        if fid is None:
            return None
        f = session.get(Falta, fid)
        return f.nombre if f else None

    # Tendencia: bolas por turno en las últimas 5 partidas finalizadas
    partidas_fin = sorted(
        [p for pid in partida_ids
         if (p := partida_map.get(pid)) and p.ganador_equipo],
        key=lambda p: p.fecha, reverse=True,
    )
    ultimas_5_ids = {p.id for p in partidas_fin[:5]}
    bolas_por_turno_reciente: Optional[float] = None
    if len(ultimas_5_ids) >= 2:
        t_rec = [t for t in turnos if t.partida_id in ultimas_5_ids]
        b_rec = sum(sum(1 for b in t.bolas_metidas if b != 0) for t in t_rec)
        bolas_por_turno_reciente = round(b_rec / len(t_rec), 2) if t_rec else 0.0

    fid8 = top_falta("bola8")
    fid9 = top_falta("bola9")

    # ── Métricas nuevas (un solo pase sobre turnos ya cargados) ──────────────────
    # turno.numero == 1 es el break; solo el jugador que rompió tiene ese turno
    breaks = [t for t in turnos if t.numero == 1]
    break_bolas = [sum(1 for b in t.bolas_metidas if b != 0) for t in breaks]
    break_bolas_media = round(sum(break_bolas) / len(break_bolas), 2) if break_bolas else 0.0
    break_con_bola_pct = round(
        sum(1 for b in break_bolas if b > 0) / len(break_bolas) * 100, 1
    ) if break_bolas else 0.0

    max_bolas_turno = max(
        (sum(1 for b in t.bolas_metidas if b != 0) for t in turnos),
        default=0,
    )

    # Histograma de bolas por turno: buckets 0, 1, 2, 3, 4+ (excl. blanca)
    histograma_bolas_turno = [0, 0, 0, 0, 0]
    for t in turnos:
        n = sum(1 for b in t.bolas_metidas if b != 0)
        histograma_bolas_turno[min(n, 4)] += 1

    total_faltas_jugador = sum(1 for t in turnos if t.falta_id)
    faltas_por_partida = round(total_faltas_jugador / partidas_jugadas, 2) if partidas_jugadas else 0.0

    # partidas finalizadas con participación (ya calculadas como partidas_fin)
    partidas_fin_count = len(partidas_fin)
    bolas_por_partida = round(bolas_metidas / partidas_fin_count, 2) if partidas_fin_count else 0.0

    # Máxima racha de bolas propias seguidas sin cambio de turno.
    # Una "visita" = turnos consecutivos del jugador mientras conserva la mesa
    # (repite=True encadena al mismo jugador). La racha acumula bolas del propio grupo
    # hasta que el turno pasa (repite=False) o gana. La blanca nunca cuenta.
    # La bola de victoria (8 en bola8, 9 en bola9) SÍ cuenta, pero solo cuando es legal
    # (el jugador gana esa partida) — así el máximo posible en una visita es un runout
    # completo (8 en bola8, 9 en bola9). Metida ilegal de la 8/9 = derrota, no suma.
    equipo_por_partida = {p.partida_id: p.equipo for p in participaciones}

    turnos_por_partida: dict[int, list[Turno]] = defaultdict(list)
    for t in turnos:
        turnos_por_partida[t.partida_id].append(t)

    max_bolas_seguidas = 0
    for pid, ts in turnos_por_partida.items():
        p = partida_map.get(pid)
        if not p:
            continue
        equipo = equipo_por_partida.get(pid, 1)
        grupo = p.equipo1_grupo if equipo == 1 else p.equipo2_grupo
        gano = p.ganador_equipo == equipo
        racha = 0
        for t in sorted(ts, key=lambda t: t.numero):
            racha += bolas_propias(t.bolas_metidas, p.modalidad, grupo, gano)
            if not t.repite:  # cambio de turno → cierra la visita
                max_bolas_seguidas = max(max_bolas_seguidas, racha)
                racha = 0
        max_bolas_seguidas = max(max_bolas_seguidas, racha)  # visita sin cerrar (partida en curso)

    return JugadorStats(
        id=jugador.id,
        nombre=jugador.nombre,
        partidas_jugadas=partidas_jugadas,
        partidas_ganadas=partidas_ganadas,
        partidas_jugadas_bola8=partidas_jugadas_bola8,
        partidas_ganadas_bola8=partidas_ganadas_bola8,
        partidas_jugadas_bola9=partidas_jugadas_bola9,
        partidas_ganadas_bola9=partidas_ganadas_bola9,
        bolas_metidas=bolas_metidas,
        bolas_por_turno=round(bolas_metidas / len(turnos), 2) if turnos else 0.0,
        turnos_con_bola_en_mano=turnos_bm,
        bolas_metidas_con_bola_en_mano=bolas_desde_bm,
        racha_actual=racha,
        falta_frecuente_bola8_id=fid8,
        falta_frecuente_bola9_id=fid9,
        falta_frecuente_bola8_nombre=falta_nombre(fid8),
        falta_frecuente_bola9_nombre=falta_nombre(fid9),
        bolas_por_turno_reciente=bolas_por_turno_reciente,
        color=jugador.color,
        activo=jugador.activo,
        racha_mejor=racha_mejor,
        duracion_promedio_min=duracion_promedio_min,
        break_bolas_media=break_bolas_media,
        break_con_bola_pct=break_con_bola_pct,
        bolas_por_partida=bolas_por_partida,
        max_bolas_turno=max_bolas_turno,
        faltas_por_partida=faltas_por_partida,
        racha_peor=racha_peor,
        histograma_bolas_turno=histograma_bolas_turno,
        max_bolas_seguidas=max_bolas_seguidas,
    )
