# app/db/session.py
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.base_class import Base

# pool_pre_ping : la base peut redémarrer sans faire échouer la requête suivante.
engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)

# expire_on_commit=False : les objets restent lisibles après l'enregistrement.
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """Session de base de données, fermée à la fin de la requête."""
    with SessionLocal() as db:
        yield db


def get_or_create[T: Base](db: Session, model: type[T], key: int, **values) -> T:
    """
    La ligne qui a cette clé, créée au besoin. Deux demandes simultanées peuvent
    vouloir la créer : la seconde reprend celle de la première.
    """
    row = db.get(model, key)
    if row is None:
        [column] = model.__mapper__.primary_key
        try:
            with db.begin_nested():
                db.add(model(**{column.key: key}, **values))
        except IntegrityError:
            pass
        db.commit()
        row = db.get_one(model, key)
    return row
