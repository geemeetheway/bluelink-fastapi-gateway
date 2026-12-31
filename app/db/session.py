# app/db/session.py
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

# pool_pre_ping : la base peut redémarrer sans faire échouer la requête suivante.
engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)

# expire_on_commit=False : les objets restent lisibles après l'enregistrement.
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """Session de base de données, fermée à la fin de la requête."""
    with SessionLocal() as db:
        yield db
