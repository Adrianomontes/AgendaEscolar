"""Configuração do Agenda Escolar (agendamento de visitas)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-troque-em-producao")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{BASE_DIR / 'agenda_escolar.db'}",
    )
    # Segundo SQLite só para auditoria / trilha de alterações
    SQLALCHEMY_BINDS = {
        "logs": os.environ.get(
            "DATABASE_LOG_URL",
            f"sqlite:///{BASE_DIR / 'agenda_escolar_log.db'}",
        ),
    }
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    APP_NOME = os.environ.get("APP_NOME", "Agenda Escolar")
    APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://127.0.0.1:5001").rstrip("/")
    # SLA informativo (minutos) exibido na confirmação automática
    SLA_MINUTOS = int(os.environ.get("SLA_MINUTOS", "30"))
    # Microsoft Graph / Outlook (opcional — escola usa Gmail)
    OUTLOOK_CLIENT_SECRET = os.environ.get("OUTLOOK_CLIENT_SECRET", "")
    # Google Calendar / Gmail
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
