"""Disponibilidade da equipe e confirmação de visitas."""
from __future__ import annotations

from datetime import date, time

from sqlalchemy import select

from app.extensions import db
from app.models import MembroEquipe, Visita


def _ids_membros_visita(visita: Visita) -> set[int]:
    ids = {m.id for m in (visita.membros or [])}
    if visita.membro_equipe_id:
        ids.add(visita.membro_equipe_id)
    return ids


def membro_ocupado(
    membro_id: int,
    data_v: date,
    hora_v: time,
    *,
    exceto_visita_id: int | None = None,
) -> bool:
    """True se o membro já tem visita pendente/confirmada no mesmo dia/hora."""
    visitas = db.session.scalars(
        select(Visita).where(
            Visita.data == data_v,
            Visita.hora == hora_v,
            Visita.status.in_(("pendente", "confirmada")),
        )
    ).all()
    for v in visitas:
        if exceto_visita_id and v.id == exceto_visita_id:
            continue
        if membro_id in _ids_membros_visita(v):
            return True
    return False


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


def carregar_membros_por_ids(
    instituicao_id: int, ids: list[int]
) -> list[MembroEquipe]:
    if not ids:
        return []
    membros = db.session.scalars(
        select(MembroEquipe).where(
            MembroEquipe.instituicao_id == instituicao_id,
            MembroEquipe.id.in_(ids),
            MembroEquipe.ativo.is_(True),
        )
    ).all()
    by_id = {m.id: m for m in membros}
    return [by_id[i] for i in ids if i in by_id]
