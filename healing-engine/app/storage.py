import datetime as dt

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from . import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    policy = Column(String, nullable=False)  # off | static | bandit
    fault_injected = Column(String, nullable=True)  # ground truth, if simulator-triggered
    target = Column(String, nullable=False)  # service the fault was injected on

    detected_at = Column(DateTime, nullable=True)
    diagnosis = Column(String, nullable=True)
    diagnosis_confidence = Column(Float, nullable=True)
    evidence_service = Column(String, nullable=True)

    attempts = Column(JSON, default=list)  # [{action, outcome, duration_s, reward}]
    resolved_at = Column(DateTime, nullable=True)
    mttr_s = Column(Float, nullable=True)
    success = Column(Boolean, nullable=True)
    unnecessary_action = Column(Boolean, default=False)
    summary = Column(String, nullable=True)
    summary_source = Column(String, nullable=True)


def init_db():
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS summary VARCHAR")
        conn.exec_driver_sql("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS summary_source VARCHAR")


def get_session():
    return SessionLocal()
