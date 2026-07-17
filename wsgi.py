"""Entrada WSGI para produção (PythonAnywhere)."""
from app import create_app

app = create_app()
