"""Entrenador: puntos débiles de cada jugador, retos y resultados de practicarlos."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session

from app.database import get_session
from app.logic_entrenador import AREAS
from app.models import Jugador, RetoResultado
from app.servicios.entrenador import EntrenadorResponse, entrenador

router = APIRouter(prefix="/api/entrenador", tags=["entrenador"])


class ResultadoCreate(BaseModel):
    area: str
    aciertos: int


def _jugador(session: Session, jugador_id: int) -> Jugador:
    jugador = session.get(Jugador, jugador_id)
    if not jugador:
        raise HTTPException(status_code=404, detail="Jugador no encontrado")
    return jugador


@router.get("/{jugador_id}", response_model=EntrenadorResponse)
def ver_entrenador(jugador_id: int, session: Session = Depends(get_session)):
    _jugador(session, jugador_id)
    return entrenador(session, jugador_id)


@router.post("/{jugador_id}/resultados", response_model=RetoResultado, status_code=201)
def apuntar_resultado(jugador_id: int, datos: ResultadoCreate, session: Session = Depends(get_session)):
    _jugador(session, jugador_id)
    if datos.area not in AREAS:
        raise HTTPException(status_code=404, detail="Reto no encontrado")
    intentos = AREAS[datos.area].reto.intentos
    if not 0 <= datos.aciertos <= intentos:
        raise HTTPException(status_code=422, detail=f"Los aciertos van de 0 a {intentos}")
    resultado = RetoResultado(jugador_id=jugador_id, area=datos.area, aciertos=datos.aciertos, intentos=intentos)
    session.add(resultado)
    session.commit()
    session.refresh(resultado)
    return resultado


@router.delete("/resultados/{resultado_id}", status_code=204)
def borrar_resultado(resultado_id: int, session: Session = Depends(get_session)):
    resultado = session.get(RetoResultado, resultado_id)
    if not resultado:
        raise HTTPException(status_code=404, detail="Resultado no encontrado")
    session.delete(resultado)
    session.commit()
