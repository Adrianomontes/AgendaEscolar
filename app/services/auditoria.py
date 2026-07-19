"""Auditoria em banco SQLite separado (agenda_escolar_log.db)."""
from __future__ import annotations

import json
from datetime import datetime

from flask import has_request_context, request
from flask_login import current_user

from app.extensions import db
from app.models import LogRegistro, Usuario


def _ator_atual() -> dict:
    dados = {
        "usuario_id": None,
        "usuario_nome": "sistema",
        "usuario_email": "",
        "usuario_papel": "",
        "instituicao_id": None,
    }
    try:
        if current_user and getattr(current_user, "is_authenticated", False):
            dados["usuario_nome"] = getattr(current_user, "nome", "") or ""
            dados["usuario_email"] = getattr(current_user, "email", "") or ""
            if isinstance(current_user, Usuario):
                dados["usuario_id"] = current_user.id
                dados["usuario_papel"] = current_user.papel or ""
                dados["instituicao_id"] = current_user.instituicao_id
            else:
                # Responsável (área pública)
                dados["usuario_id"] = getattr(current_user, "id", None)
                dados["usuario_papel"] = "responsavel"
    except Exception:
        pass
    return dados


def registrar_log(
    acao: str,
    *,
    entidade: str = "",
    entidade_id: int | None = None,
    protocolo: str = "",
    resumo: str = "",
    detalhes: dict | str | None = None,
    instituicao_id: int | None = None,
) -> LogRegistro | None:
    """Grava uma linha no banco de logs (nunca interrompe a operação principal)."""
    try:
        ator = _ator_atual()
        if isinstance(detalhes, dict):
            det_txt = json.dumps(detalhes, ensure_ascii=False, default=str)[:4000]
        else:
            det_txt = (str(detalhes) if detalhes is not None else "")[:4000]
        ip = ""
        if has_request_context():
            ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "")[:60]

        row = LogRegistro(
            criado_em=datetime.utcnow(),
            instituicao_id=instituicao_id or ator.get("instituicao_id"),
            usuario_id=ator.get("usuario_id"),
            usuario_nome=(ator.get("usuario_nome") or "")[:180],
            usuario_email=(ator.get("usuario_email") or "")[:255],
            usuario_papel=(ator.get("usuario_papel") or "")[:40],
            acao=(acao or "acao")[:80],
            entidade=(entidade or "")[:60],
            entidade_id=entidade_id,
            protocolo=(protocolo or "")[:40],
            resumo=(resumo or "")[:500],
            detalhes=det_txt,
            ip=ip,
        )
        db.session.add(row)
        db.session.commit()
        return row
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return None


def listar_logs(
    instituicao_id: int | None = None,
    *,
    limite: int = 200,
) -> list[LogRegistro]:
    q = LogRegistro.query.order_by(LogRegistro.criado_em.desc())
    if instituicao_id is not None:
        q = q.filter(
            (LogRegistro.instituicao_id == instituicao_id)
            | (LogRegistro.instituicao_id.is_(None))
        )
    return q.limit(limite).all()
