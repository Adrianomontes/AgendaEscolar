"""Horários disponíveis e protocolos de visita."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select

from app.extensions import db
from app.models import AgendaConfig, Visita


def gerar_protocolo() -> str:
    hoje = datetime.utcnow().strftime("%Y%m%d")
    prefixo = f"VIS-{hoje}-"
    ultimo = db.session.scalar(
        select(Visita.protocolo)
        .where(Visita.protocolo.like(f"{prefixo}%"))
        .order_by(Visita.id.desc())
        .limit(1)
    )
    seq = 1
    if ultimo:
        try:
            seq = int(str(ultimo).rsplit("-", 1)[-1]) + 1
        except ValueError:
            seq = 1
    return f"{prefixo}{seq:04d}"


def _slots_no_intervalo(inicio: time, fim: time, passo_min: int = 60) -> list[time]:
    slots = []
    cur = datetime.combine(date.today(), inicio)
    end = datetime.combine(date.today(), fim)
    while cur < end:
        slots.append(cur.time())
        cur += timedelta(minutes=passo_min)
    return slots


def horarios_disponiveis(instituicao_id: int, dia: date) -> list[dict]:
    """Lista horários livres para o dia (considera vagas e visitas ativas)."""
    if dia < date.today():
        return []
    configs = db.session.scalars(
        select(AgendaConfig).where(
            AgendaConfig.instituicao_id == instituicao_id,
            AgendaConfig.dia_semana == dia.weekday(),
            AgendaConfig.ativo.is_(True),
        )
    ).all()
    if not configs:
        return []

    ocupadas = db.session.execute(
        select(Visita.hora, func.count())
        .where(
            Visita.instituicao_id == instituicao_id,
            Visita.data == dia,
            Visita.status.in_(("pendente", "confirmada")),
        )
        .group_by(Visita.hora)
    ).all()
    mapa_ocup = {r[0]: int(r[1]) for r in ocupadas}

    saida = []
    vistos = set()
    for cfg in configs:
        for h in _slots_no_intervalo(cfg.hora_inicio, cfg.hora_fim):
            if h in vistos:
                continue
            vistos.add(h)
            usados = mapa_ocup.get(h, 0)
            vagas = max(0, int(cfg.vagas_por_horario or 1) - usados)
            if vagas > 0:
                saida.append({"hora": h.strftime("%H:%M"), "vagas": vagas})
    saida.sort(key=lambda x: x["hora"])
    return saida


def criar_visita(
    *,
    instituicao_id: int,
    responsavel_id: int,
    data_visita: date,
    hora_visita: time,
    faixa: str,
    nome_aluno: str,
    idade_aluno: str,
    observacao: str,
) -> Visita:
    livres = {s["hora"] for s in horarios_disponiveis(instituicao_id, data_visita)}
    hora_str = hora_visita.strftime("%H:%M")
    if hora_str not in livres:
        raise ValueError("Horário indisponível. Escolha outro.")

    visita = Visita(
        instituicao_id=instituicao_id,
        responsavel_id=responsavel_id,
        protocolo=gerar_protocolo(),
        data=data_visita,
        hora=hora_visita,
        faixa=faixa or "outra",
        nome_aluno=(nome_aluno or "").strip()[:180] or None,
        idade_aluno=(idade_aluno or "").strip()[:40] or None,
        observacao=(observacao or "").strip()[:2000] or None,
        status="pendente",
    )
    db.session.add(visita)
    db.session.commit()
    return visita
