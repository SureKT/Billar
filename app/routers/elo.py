from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.database import get_session
from app.servicios.elo import EloJugador, VentajaSugerida, ranking_elo, ventaja

router = APIRouter(prefix="/api/elo", tags=["elo"])


@router.get("", response_model=list[EloJugador])
def ranking(session: Session = Depends(get_session)):
    """Nivel de cada jugador y su evolución, con todas las partidas terminadas."""
    return ranking_elo(session)


@router.get("/ventaja", response_model=VentajaSugerida)
def ventaja_sugerida(equipo1: str, equipo2: str, session: Session = Depends(get_session)):
    """Comodines que igualarían la partida. Los equipos, como ids separados por comas."""
    try:
        eq1, eq2 = ([int(x) for x in e.split(",") if x.strip()] for e in (equipo1, equipo2))
    except ValueError:
        raise HTTPException(status_code=400, detail="Equipos inválidos")
    if not eq1 or not eq2 or set(eq1) & set(eq2):
        raise HTTPException(status_code=400, detail="Equipos inválidos")
    return ventaja(session, eq1, eq2)
