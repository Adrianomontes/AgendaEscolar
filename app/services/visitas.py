"""Horários disponíveis e protocolos de visita."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select

from app.extensions import db
from app.models import AgendaConfig, Visita, faixa_da_serie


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


def horarios_disponiveis(
    instituicao_id: int,
    dia: date,
    *,
    exceto_visita_id: int | None = None,
) -> list[dict]:
    """Lista horários livres para o dia (considera vagas e visitas ativas)."""
    if dia < date.today() and not exceto_visita_id:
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

    q_ocup = (
        select(Visita.hora, func.count())
        .where(
            Visita.instituicao_id == instituicao_id,
            Visita.data == dia,
            Visita.status.in_(("pendente", "confirmada")),
        )
        .group_by(Visita.hora)
    )
    if exceto_visita_id:
        q_ocup = q_ocup.where(Visita.id != exceto_visita_id)
    ocupadas = db.session.execute(q_ocup).all()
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


def _parse_data(valor) -> date | None:
    if not valor:
        return None
    if isinstance(valor, date):
        return valor
    try:
        return datetime.strptime(str(valor)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _aplicar_dados_solicitacao(visita: Visita, dados: dict) -> None:
    serie = (dados.get("serie_pretendida") or "").strip() or None
    faixa = (dados.get("faixa") or "").strip()
    if not faixa or faixa == "outra":
        faixa = faixa_da_serie(serie)

    visita.faixa = faixa or "outra"
    visita.nome_aluno = (dados.get("nome_aluno") or "").strip()[:180] or None
    visita.nome_mae = (dados.get("nome_mae") or "").strip()[:180] or None
    visita.nome_pai = (dados.get("nome_pai") or "").strip()[:180] or None
    visita.telefone_contato = (dados.get("telefone_contato") or "").strip()[:40] or None
    visita.serie_pretendida = serie[:40] if serie else None
    visita.periodo_pretendido = (dados.get("periodo_pretendido") or "").strip()[:20] or None
    visita.ano_pretendido = (dados.get("ano_pretendido") or "").strip()[:10] or None
    visita.unidade = (dados.get("unidade") or "").strip()[:40] or None
    visita.data_nascimento = _parse_data(dados.get("data_nascimento"))
    visita.idade_aluno = (dados.get("idade_aluno") or "").strip()[:40] or None
    visita.origem_contato = (dados.get("origem_contato") or "").strip()[:40] or None
    visita.observacao = (dados.get("observacao") or "").strip()[:2000] or None


def _aplicar_resultado(visita: Visita, dados: dict) -> None:
    if "presente" in dados:
        visita.presente = (dados.get("presente") or "").strip()[:10]
    if "data_reserva" in dados:
        visita.data_reserva = _parse_data(dados.get("data_reserva"))
    if "posicao" in dados:
        visita.posicao = (dados.get("posicao") or "").strip()[:120] or None
    if "resultado" in dados:
        visita.resultado = (dados.get("resultado") or "").strip()[:40] or None
    if "motivo_aceite" in dados:
        visita.motivo_aceite = (dados.get("motivo_aceite") or "").strip()[:255] or None
    if "motivo_desistencia" in dados:
        visita.motivo_desistencia = (
            (dados.get("motivo_desistencia") or "").strip()[:2000] or None
        )
    if "pontos_melhoria" in dados:
        visita.pontos_melhoria = (
            (dados.get("pontos_melhoria") or "").strip()[:2000] or None
        )
    # Marca como realizada quando há resultado preenchido
    if visita.resultado and visita.status == "confirmada":
        visita.status = "realizada"


def aplicar_resultado(visita: Visita, dados: dict) -> None:
    _aplicar_resultado(visita, dados)


def criar_visita(
    *,
    instituicao_id: int,
    responsavel_id: int,
    data_visita: date,
    hora_visita: time,
    dados_solicitacao: dict | None = None,
    status: str = "pendente",
    membros: list | None = None,
    atendido_por_id: int | None = None,
    ignorar_grade: bool = False,
    # compatibilidade com chamadas antigas
    faixa: str = "outra",
    nome_aluno: str = "",
    idade_aluno: str = "",
    observacao: str = "",
    membro_equipe_id: int | None = None,
) -> Visita:
    hora_str = hora_visita.strftime("%H:%M")
    if not ignorar_grade:
        livres = {s["hora"] for s in horarios_disponiveis(instituicao_id, data_visita)}
        if hora_str not in livres:
            raise ValueError("Horário indisponível. Escolha outro.")

    if status not in ("pendente", "confirmada", "recusada", "cancelada", "realizada"):
        status = "pendente"

    dados = dict(dados_solicitacao or {})
    dados.setdefault("faixa", faixa)
    dados.setdefault("nome_aluno", nome_aluno)
    dados.setdefault("idade_aluno", idade_aluno)
    dados.setdefault("observacao", observacao)

    visita = Visita(
        instituicao_id=instituicao_id,
        responsavel_id=responsavel_id,
        protocolo=gerar_protocolo(),
        data=data_visita,
        hora=hora_visita,
        status=status,
        atendido_por_id=atendido_por_id,
    )
    _aplicar_dados_solicitacao(visita, dados)

    lista = list(membros or [])
    if status in ("pendente", "confirmada", "realizada"):
        if not lista and membro_equipe_id:
            from app.models import MembroEquipe

            m = db.session.get(MembroEquipe, membro_equipe_id)
            if m:
                lista = [m]
        if lista:
            visita.definir_membros(lista)
        else:
            visita.limpar_membros()
    else:
        visita.limpar_membros()

    db.session.add(visita)
    db.session.commit()
    return visita


def atualizar_visita(
    visita: Visita,
    *,
    data_visita: date,
    hora_visita: time,
    dados_solicitacao: dict | None = None,
    dados_resultado: dict | None = None,
    status: str,
    membros: list | None = None,
) -> Visita:
    livres = {
        s["hora"]
        for s in horarios_disponiveis(
            visita.instituicao_id, data_visita, exceto_visita_id=visita.id
        )
    }
    hora_str = hora_visita.strftime("%H:%M")
    horario_ok = hora_str in livres or (
        visita.data == data_visita and visita.hora == hora_visita
    )
    if status in ("pendente", "confirmada") and not horario_ok:
        raise ValueError("Horário indisponível para essa data.")

    visita.data = data_visita
    visita.hora = hora_visita
    if dados_solicitacao is not None:
        _aplicar_dados_solicitacao(visita, dados_solicitacao)
    if dados_resultado is not None:
        _aplicar_resultado(visita, dados_resultado)

    visita.status = (
        status
        if status
        in ("pendente", "confirmada", "recusada", "cancelada", "realizada")
        else visita.status
    )
    if visita.status in ("pendente", "confirmada"):
        if membros is not None:
            if membros:
                visita.definir_membros(membros)
            else:
                visita.limpar_membros()
    elif visita.status == "realizada":
        if membros is not None and membros:
            visita.definir_membros(membros)
    elif visita.status in ("cancelada", "recusada"):
        visita.limpar_membros()
    db.session.commit()
    return visita
