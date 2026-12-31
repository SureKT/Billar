import os

from sqlmodel import SQLModel, Session, create_engine

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./billar.db")
engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False})

FALTAS = [
    {"nombre": "Blanca dentro (Scratch)",        "penalizacion": "bola_en_mano"},
    {"nombre": "No toca objetivo legal",         "penalizacion": "bola_en_mano"},
    {"nombre": "Falta de banda",                 "penalizacion": "bola_en_mano"},
    {"nombre": "Bola fuera de mesa",             "penalizacion": "bola_en_mano"},
    {"nombre": "Bolas en movimiento",            "penalizacion": "bola_en_mano"},
    {"nombre": "Tocar bolas con cuerpo/taco",    "penalizacion": "bola_en_mano"},
    {"nombre": "Pie en el suelo",                "penalizacion": "bola_en_mano"},
    {"nombre": "Doble golpe",                    "penalizacion": "bola_en_mano"},
    {"nombre": "Bola 8 ilegal",                  "penalizacion": "pierde_partida"},
    {"nombre": "Tres faltas consecutivas",       "penalizacion": "pierde_partida"},
    {"nombre": "Tronera incorrecta",             "penalizacion": "pierde_partida"},
]


def init_db():
    SQLModel.metadata.create_all(engine)
    _migrate()
    _seed_datos_base()


def _migrate():
    """Migraciones incrementales para DBs existentes (ALTER TABLE idempotentes)."""
    from sqlalchemy import text
    with engine.connect() as conn:
        for stmt in [
            "ALTER TABLE partida ADD COLUMN fecha_fin DATETIME",
            "ALTER TABLE jugador ADD COLUMN color TEXT",
            "ALTER TABLE jugador ADD COLUMN activo INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE jugador ADD COLUMN en_wrapped BOOLEAN NOT NULL DEFAULT 1",
            "ALTER TABLE turno ADD COLUMN faltas_ids_json TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE partida ADD COLUMN equipo1_nombre TEXT",
            "ALTER TABLE partida ADD COLUMN equipo2_nombre TEXT",
            "ALTER TABLE tiro ADD COLUMN bandas_blanca INTEGER",
            "ALTER TABLE tiro ADD COLUMN entradas_json TEXT NOT NULL DEFAULT '{}'",
            "ALTER TABLE turno ADD COLUMN anulado BOOLEAN NOT NULL DEFAULT 0",
            "ALTER TABLE partida ADD COLUMN ventaja_equipo INTEGER",
            "ALTER TABLE partida ADD COLUMN ventaja_comodines INTEGER NOT NULL DEFAULT 0",
            "CREATE INDEX IF NOT EXISTS ix_turno_partida_id ON turno (partida_id)",
            "CREATE TABLE IF NOT EXISTS nombreequipo (id INTEGER PRIMARY KEY AUTOINCREMENT, jugadores_key TEXT UNIQUE NOT NULL, nombre TEXT NOT NULL)",
        ]:
            try:
                conn.execute(text(stmt))
                conn.commit()
            except Exception:
                pass  # columna ya existe — ignorar


def get_session():
    with Session(engine) as session:
        yield session


def _seed_datos_base():
    from sqlmodel import Session, select
    from app.models import Bola, Falta

    with Session(engine) as session:
        # Bolas
        if not session.exec(select(Bola)).first():
            bolas = [Bola(numero=0, tipo="blanca")]
            bolas += [Bola(numero=n, tipo="lisa") for n in range(1, 8)]
            bolas.append(Bola(numero=8, tipo="ocho"))
            bolas += [Bola(numero=n, tipo="rayada") for n in range(9, 16)]
            session.add_all(bolas)

        # Faltas: upsert por nombre — preserva IDs para no romper falta_id en turnos existentes
        existentes = {f.nombre: f for f in session.exec(select(Falta)).all()}
        for fdata in FALTAS:
            if fdata["nombre"] in existentes:
                existentes[fdata["nombre"]].penalizacion = fdata["penalizacion"]
            else:
                session.add(Falta(nombre=fdata["nombre"], penalizacion=fdata["penalizacion"]))

        session.commit()
