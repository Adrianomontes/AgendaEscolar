"""Disponibilidade da equipe e confirmação de visitas."""
from __future__ import annotations

from datetime import date, time

from sqlalchemy import select

from app.extensions import db
from app.models import MembroEquipe, Visita


def membro_ocupado(
    membro_id: int,
    data_v: date,
    hora_v: time,
    *,
    exceto_visita_id: int | None = None,
) -> bool:
    """True se o membro já tem visita confirmada no mesmo dia/hora."""
    q = select(Visita.id).where(
        Visita.membro_equipe_id == membro_id,
        Visita.data == data_v,
        Visita.hora == hora_v,
        Visita.status == "confirmada",
    )
    if exceto_visita_id:
        q = q.where(Visita.id != exceto_visita_id)
    return db.session.scalar(q.limit(1)) is not None


def membros_disponiveis(
    instituicao_id: int,
    data_v: date,
    hora_v: time,
    faixa: str | None = None,
    *,
    exceto_visita_id: int | None = None,
) -> list[MembroEquipe]:
    """Membros ativos livres naquele horário (filtro opcional por setor/faixa)."""
    todos = db.session.scalars(
        select(MembroEquipe)
        .where(
            MembroEquipe.instituicao_id == instituicao_id,
            MembroEquipe.ativo.is_(True),
        )
        .order_by(MembroEquipe.nome)
    ).all()

    livres = []
    for m in todos:
        setores = m.lista_setores()
        if faixa and setores and faixa not in setores:
            continue
        if membro_ocupado(m.id, data_v, hora_v, exceto_visita_id=exceto_visita_id):
            continue
        livres.append(m)
    return livres
