from datetime import datetime, timezone
from typing import Optional
from sqlmodel import Field, SQLModel, Relationship
from sqlalchemy import UniqueConstraint
from functools import lru_cache
import json


@lru_cache(maxsize=4096)
def _numeros(texto: str) -> tuple[int, ...]:
    """Lista guardada en JSON. En caché: las estadísticas releen los mismos turnos muchas veces."""
    try:
        valor = json.loads(texto)
    except (json.JSONDecodeError, TypeError):
        return ()
    return tuple(valor) if isinstance(valor, list) else ()


class Jugador(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    nombre: str = Field(index=True, unique=True)
    color: Optional[str] = Field(default=None)  # hex, p.ej. "#3b82f6"
    activo: bool = Field(default=True)           # False → oculto en mix/stats/nueva partida
    en_wrapped: bool = Field(default=True)       # False → el Wrapped no cuenta sus partidas

    turnos: list["Turno"] = Relationship(back_populates="jugador")


class Bola(SQLModel, table=True):
    numero: int = Field(primary_key=True)  # 0-15
    tipo: str  # "lisa", "rayada", "blanca", "ocho"


# Tabla de enlace jugadores <-> partidas
class PartidaJugador(SQLModel, table=True):
    partida_id: Optional[int] = Field(default=None, foreign_key="partida.id", primary_key=True)
    jugador_id: Optional[int] = Field(default=None, foreign_key="jugador.id", primary_key=True, index=True)
    equipo: int  # 1 o 2
    orden: int   # posición en la lista circular


class Partida(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    modalidad: str = Field(default="bola8")  # "bola8" | "bola9"
    fecha: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    fecha_fin: Optional[datetime] = Field(default=None)   # se rellena al finalizar
    estado: str = Field(default="en_curso")  # "en_curso" | "finalizada"
    ganador_equipo: Optional[int] = Field(default=None)  # 1 o 2

    # Grupos asignados (null hasta que se asignen)
    equipo1_grupo: Optional[str] = Field(default=None)  # "lisas" | "rayadas"
    equipo2_grupo: Optional[str] = Field(default=None)

    # Nombres de equipo (opcionales)
    equipo1_nombre: Optional[str] = Field(default=None)
    equipo2_nombre: Optional[str] = Field(default=None)

    # Ventaja con la que se jugó: comodines (bola en mano a elegir) de uno de los equipos
    ventaja_equipo: Optional[int] = Field(default=None)  # 1 o 2
    ventaja_comodines: int = Field(default=0)

    # Siguiente turno
    siguiente_jugador_id: Optional[int] = Field(default=None, foreign_key="jugador.id")
    bola_en_mano: bool = Field(default=False)

    turnos: list["Turno"] = Relationship(back_populates="partida")


class Falta(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    nombre: str = Field(unique=True)
    penalizacion: str  # "bola_en_mano" | "pierde_partida" | "ninguna"

    turnos: list["Turno"] = Relationship(back_populates="falta")


class Turno(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("partida_id", "numero", name="uq_turno_partida_numero"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    partida_id: int = Field(foreign_key="partida.id", index=True)
    jugador_id: int = Field(foreign_key="jugador.id", index=True)
    falta_id: Optional[int] = Field(default=None, foreign_key="falta.id")
    numero: int             # orden dentro de la partida (1-based)
    repite: bool = Field(default=False)
    bola_en_mano: bool = Field(default=False)  # si este turno tenía bola en mano disponible
    es_respot: bool = Field(default=False)           # bola9: 9+blanca simultáneas → respot
    bolas_metidas_json: str = Field(default="[]")   # JSON list de números de bola
    faltas_ids_json: str = Field(default="[]")       # JSON list de IDs de falta (todas las del turno)
    # Quedó detrás del final al corregir un turno anterior. No cuenta, pero se conserva: si se
    # deshace la corrección, la partida vuelve a estar como estaba.
    anulado: bool = Field(default=False)

    partida: Optional[Partida] = Relationship(back_populates="turnos")
    jugador: Optional[Jugador] = Relationship(back_populates="turnos")
    falta: Optional[Falta] = Relationship(back_populates="turnos")

    @property
    def bolas_metidas(self) -> list[int]:
        return list(_numeros(self.bolas_metidas_json or "[]"))

    @bolas_metidas.setter
    def bolas_metidas(self, value: list[int]):
        self.bolas_metidas_json = json.dumps(value if value is not None else [])

    @property
    def bolas_caidas(self) -> list[int]:
        """Todas las que cayeron: también la 9 metida con falta, que vuelve a la mesa y no
        cuenta como metida."""
        return self.bolas_metidas + ([9] if self.es_respot else [])

    @property
    def faltas_ids(self) -> list[int]:
        return list(_numeros(self.faltas_ids_json or "[]"))

    @faltas_ids.setter
    def faltas_ids(self, value: list[int]):
        self.faltas_ids_json = json.dumps(value if value is not None else [])


class Tiro(SQLModel, table=True):
    """Lo que vio la cámara en un tiro: vídeo, bolas y posiciones (lo escribe vision/).

    Es independiente del turno: el turno es lo que cuenta para la partida y se puede
    corregir; el tiro queda como se vio, para poder compararlos.
    """
    id: Optional[int] = Field(default=None, primary_key=True)
    partida_id: int = Field(foreign_key="partida.id", index=True)
    # Turno que registró la propia cámara. Null si el turno se apuntó a mano: entonces se
    # deduce por orden y bolas al listar (logic_tiros.emparejar).
    turno_id: Optional[int] = Field(default=None, foreign_key="turno.id", index=True)
    inicio: datetime                       # UTC, cuando arranca la blanca
    duracion: float                        # segundos del clip
    antelacion: float = Field(default=0)   # segundos del clip antes de `inicio`
    saque: bool = Field(default=False)
    metidas_json: str = Field(default="[]")
    toca: Optional[int] = Field(default=None)        # primera bola que tocó la blanca
    toca_segura: bool = Field(default=False)         # False: no se miró o hay duda
    # {numero: [x, y]} con x, y en fracción del ancho y el largo del tapete
    antes_json: str = Field(default="{}")
    despues_json: str = Field(default="{}")
    clip: bool = Field(default=False)      # ya hay vídeo en disco
    # Bandas que tocó la blanca antes de la primera bola. Null: no tocó bola o no se vio bien
    bandas_blanca: Optional[int] = Field(default=None)
    # {bola metida: [bandas que tocó, tronera]}, solo las que se siguieron hasta el final
    # (tronera: índice en logic_punteria.TRONERAS)
    entradas_json: str = Field(default="{}")

    @property
    def metidas(self) -> list[int]:
        return json.loads(self.metidas_json or "[]")

    @property
    def antes(self) -> dict[str, list[float]]:
        return json.loads(self.antes_json or "{}")

    @property
    def entradas(self) -> dict[int, tuple[int, int]]:
        return {int(n): tuple(e) for n, e in json.loads(self.entradas_json or "{}").items()}


class Camara(SQLModel, table=True):
    """Ajuste de la cámara de la mesa: una sola fila (id=1), porque hay una sola mesa."""
    id: int = Field(default=1, primary_key=True)
    automatico: bool = Field(default=True)   # la cámara apunta los turnos
    # Desde cuándo (UTC): un tiro anterior al cambio ya lo apuntó, o no, una persona
    desde: Optional[datetime] = Field(default=None)


class RetoResultado(SQLModel, table=True):
    """Una tanda de un reto del entrenador (los retos están en logic_entrenador.AREAS)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    jugador_id: int = Field(foreign_key="jugador.id", index=True)
    area: str
    fecha: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    aciertos: int
    intentos: int


class NombreEquipo(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    jugadores_key: str = Field(unique=True)  # sorted IDs joined by comma e.g. "1,3"
    nombre: str


class Torneo(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    nombre: str
    modalidad: str = Field(default="bola8")  # "bola8" | "bola9"
    estado: str = Field(default="en_curso")  # "en_curso" | "finalizado"
    fecha: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    fecha_fin: Optional[datetime] = Field(default=None)


class TorneoJugador(SQLModel, table=True):
    torneo_id: Optional[int] = Field(default=None, foreign_key="torneo.id", primary_key=True)
    jugador_id: Optional[int] = Field(default=None, foreign_key="jugador.id", primary_key=True)


class TorneoEnfrentamiento(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    torneo_id: int = Field(foreign_key="torneo.id", index=True)
    jugador1_id: int = Field(foreign_key="jugador.id")
    jugador2_id: int = Field(foreign_key="jugador.id")
    partida_id: Optional[int] = Field(default=None, foreign_key="partida.id")
