from collections.abc import Generator

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_database_url

DATABASE_URL = get_database_url()
engine_options = {"connect_args": {"check_same_thread": False}} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
    if "security_rules" in inspect(engine).get_table_names():
        columns = {column["name"] for column in inspect(engine).get_columns("security_rules")}
        migrations = {
            "application_status": "VARCHAR(20) NOT NULL DEFAULT 'not_applied'",
            "applied_configuration": "JSON",
            "application_error": "TEXT",
            "last_applied_at": "DATETIME",
        }
        with engine.begin() as connection:
            for name, column_type in migrations.items():
                if name not in columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE security_rules ADD COLUMN {name} {column_type}"
                    )
    if "deployments" in inspect(engine).get_table_names():
        columns = {column["name"] for column in inspect(engine).get_columns("deployments")}
        migrations = {
            "jenkins_build_url": "VARCHAR(2048)",
            "jenkins_triggered": "BOOLEAN NOT NULL DEFAULT 0",
        }
        with engine.begin() as connection:
            for name, column_type in migrations.items():
                if name not in columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE deployments ADD COLUMN {name} {column_type}"
                    )


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
