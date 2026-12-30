"""
Cómo terminó una partida: se deduce del turno que la cerró, sin guardar nada.
"""
from pydantic import BaseModel
from sqlmodel import Session, select

from app.models import Falta, Partida, PartidaJugador, Turno


class MotivoFin(BaseModel):
    texto: str
    por_falta: bool   # True = la perdió el rival del ganador, no la ganó con su tiro


def _motivo_turno(partida: Partida, turno: Turno, falta: Falta | None, gana_quien_tira: bool) -> MotivoFin | None:
    """El motivo si ese turno cierra la partida; None si la partida sigue."""
    bolas = turno.bolas_metidas

    # Bola 9: con falta la 9 vuelve a la mesa, así que solo cierra si entra limpia.
    # La 8 es una bola más.
    if partida.modalidad == "bola9":
        if 9 in bolas and falta is None:
            return MotivoFin(texto="Golden Break" if turno.numero == 1 else "Bola 9 válida", por_falta=False)
    # Bola 8: meterla siempre cierra. Manda quién ganó: la falta del turno puede ser
    # cualquiera (8 + banda, 8 + blanca) y en el saque ni siquiera se guarda.
    elif 8 in bolas:
        if gana_quien_tira:
            return MotivoFin(texto="Golden Break" if turno.numero == 1 else "Bola 8 válida", por_falta=False)
        return MotivoFin(texto="Bola 8 ilegal", por_falta=True)

    if falta and falta.penalizacion == "pierde_partida":
        return MotivoFin(texto=falta.nombre, por_falta=True)
    return None


def motivos_fin(session: Session, partidas: list[Partida]) -> dict[int, MotivoFin]:
    """{partida_id: motivo} de las finalizadas. Sin entrada si sus turnos no lo explican."""
    return {pid: motivo for pid, (_, motivo) in cierres(session, partidas).items()}


def cierres(session: Session, partidas: list[Partida]) -> dict[int, tuple[Turno, MotivoFin]]:
    """Como `motivos_fin`, con el turno que cerró la partida."""
    finalizadas = {p.id: p for p in partidas if p.estado == "finalizada"}
    if not finalizadas:
        return {}
    faltas = {f.id: f for f in session.exec(select(Falta)).all()}
    equipo = {(pj.partida_id, pj.jugador_id): pj.equipo
              for pj in session.exec(select(PartidaJugador).where(PartidaJugador.partida_id.in_(finalizadas))).all()}

    motivos: dict[int, tuple[Turno, MotivoFin]] = {}
    # El primero que cierra, no el último: al corregir un turno anterior pueden quedar otros detrás.
    turnos = session.exec(
        select(Turno).where(Turno.partida_id.in_(finalizadas)).order_by(Turno.partida_id, Turno.numero)
    ).all()
    for t in turnos:
        if t.partida_id in motivos:
            continue
        partida = finalizadas[t.partida_id]
        gana = equipo.get((t.partida_id, t.jugador_id)) == partida.ganador_equipo
        motivo = _motivo_turno(partida, t, faltas.get(t.falta_id), gana)
        if motivo:
            motivos[t.partida_id] = (t, motivo)
    return motivos
