"""El Wrapped: resumen del año por jugador y del grupo."""
from fastapi import APIRouter, Depends, Path
from sqlmodel import Session

from app.database import get_session
from app.servicios.wrapped import Wrapped, wrapped

router = APIRouter(prefix="/api/wrapped", tags=["wrapped"])


@router.get("/{anio}", response_model=Wrapped)
def ver_wrapped(anio: int = Path(ge=2000, le=2100), session: Session = Depends(get_session)):
    return wrapped(session, anio)
