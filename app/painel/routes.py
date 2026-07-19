from functools import wraps

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from app.extensions import db
from app.models import (
    FAIXAS,
    ORIGENS_CONTATO,
    PAPEIS,
    PERIODOS,
    PRESENTES,
    RESULTADOS,
    SERIES_PRETENDIDAS,
    STATUS_VISITA,
    TELAS,
    UNIDADES,
    MembroEquipe,
    Usuario,
    Visita,
)
from app.services.equipe import carregar_membros_por_ids, membro_ocupado, membros_disponiveis

painel_bp = Blueprint("painel", __name__)


def _sync_gmail_visita(visita, *, remover: bool = False) -> None:
    """Sincroniza (ou remove) evento no Gmail e mostra flash amigável."""
    try:
        from app.services.gmail_calendar import remover_evento_visita, sincronizar_visita_gmail

        if remover:
            sync = remover_evento_visita(visita)
        else:
            sync = sincronizar_visita_gmail(visita)
        if sync.get("ok"):
            msg = sync.get("mensagem") or "Gmail sincronizado."
            if sync.get("html_link"):
                msg = f"{msg} — {sync['html_link']}"
            flash(msg, "info")
        elif sync.get("mensagem") and "inativa" not in (sync.get("mensagem") or ""):
            flash(f"Gmail: {sync['mensagem']}", "warning")
    except Exception as exc:
        flash(f"Falha ao sincronizar Gmail: {exc}", "warning")


def escola_requerida(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not isinstance(current_user, Usuario):
            flash("Área exclusiva da equipe escolar.", "warning")
            return redirect(url_for("publico.index"))
        return view(*args, **kwargs)

    return wrapper


def _aplicar_exclusoes_gmail() -> None:
    """Se o evento sumiu no Gmail, desmarca equipe e volta visita a pendente."""
    try:
        from app.services.gmail_calendar import verificar_exclusoes_gmail

        avisos = verificar_exclusoes_gmail(current_user.instituicao_id)
        for msg in avisos:
            flash(msg, "warning")
    except Exception as exc:
        current_app.logger.warning("Reconciliação Gmail falhou: %s", exc)


def tela_requerida(tela: str):
    """Exige permissão de tela (configurada pelo admin)."""

    def decorator(view):
        @wraps(view)
        @escola_requerida
        def wrapper(*args, **kwargs):
            if not current_user.tem_acesso(tela):
                flash("Você não tem permissão para acessar esta tela.", "warning")
                return redirect(url_for(current_user.endpoint_home()))
            return view(*args, **kwargs)

        return wrapper

    return decorator


def tela_qualquer(*telas: str):
    def decorator(view):
        @wraps(view)
        @escola_requerida
        def wrapper(*args, **kwargs):
            if not any(current_user.tem_acesso(t) for t in telas):
                flash("Você não tem permissão para acessar esta tela.", "warning")
                return redirect(url_for(current_user.endpoint_home()))
            return view(*args, **kwargs)

        return wrapper

    return decorator


@painel_bp.route("/")
@tela_requerida("painel")
def dashboard():
    _aplicar_exclusoes_gmail()
    q = select(Visita).where(Visita.instituicao_id == current_user.instituicao_id)
    faixas = current_user.lista_faixas()
    if current_user.papel == "pedagogico" and faixas and not current_user.is_admin:
        q = q.where(Visita.faixa.in_(faixas))
    pendentes = db.session.scalars(
        q.where(Visita.status == "pendente").order_by(Visita.data, Visita.hora)
    ).all()
    # Membros livres por visita (para o dropdown)
    opcoes = {
        v.id: membros_disponiveis(
            current_user.instituicao_id, v.data, v.hora, v.faixa, exceto_visita_id=v.id
        )
        for v in pendentes
    }
    proximas = db.session.scalars(
        select(Visita)
        .where(
            Visita.instituicao_id == current_user.instituicao_id,
            Visita.status == "confirmada",
        )
        .order_by(Visita.data, Visita.hora)
        .limit(15)
    ).all()
    baixas_pendentes = db.session.scalars(
        select(Visita)
        .where(
            Visita.instituicao_id == current_user.instituicao_id,
            Visita.status == "confirmada",
            Visita.cancelamento_solicitado.is_(True),
        )
        .order_by(Visita.cancelamento_solicitado_em.desc())
    ).all()
    return render_template(
        "painel/dashboard.html",
        pendentes=pendentes,
        proximas=proximas,
        opcoes_membros=opcoes,
        baixas_pendentes=baixas_pendentes,
        pode_autorizar_baixa=current_user.pode_baixar_confirmada(),
    )


@painel_bp.route("/recepcao")
@tela_requerida("recepcao")
def recepcao():
    """Calendário mensal da recepção: clique no dia → lista de visitas."""
    from calendar import Calendar
    from datetime import date

    _aplicar_exclusoes_gmail()
    hoje = date.today()
    try:
        ano = int(request.args.get("ano") or hoje.year)
        mes = int(request.args.get("mes") or hoje.month)
    except ValueError:
        ano, mes = hoje.year, hoje.month
    if mes < 1 or mes > 12:
        mes = hoje.month

    data_sel = None
    data_str = (request.args.get("data") or "").strip()
    if data_str:
        try:
            from datetime import datetime

            data_sel = datetime.strptime(data_str, "%Y-%m-%d").date()
            ano, mes = data_sel.year, data_sel.month
        except ValueError:
            data_sel = None
    if data_sel is None:
        data_sel = hoje if (hoje.year == ano and hoje.month == mes) else date(ano, mes, 1)

    # Contagem e lista do mês (pendente + confirmada — o que a recepção precisa ver)
    inicio_mes = date(ano, mes, 1)
    if mes == 12:
        fim_mes = date(ano + 1, 1, 1)
    else:
        fim_mes = date(ano, mes + 1, 1)

    visitas_mes = db.session.scalars(
        select(Visita)
        .where(
            Visita.instituicao_id == current_user.instituicao_id,
            Visita.data >= inicio_mes,
            Visita.data < fim_mes,
            Visita.status.in_(("pendente", "confirmada")),
        )
        .order_by(Visita.data, Visita.hora)
    ).all()

    contagem = {}
    for v in visitas_mes:
        contagem[v.data] = contagem.get(v.data, 0) + 1

    visitas_dia = [v for v in visitas_mes if v.data == data_sel]

    # Grade: semanas começando na segunda
    cal = Calendar(firstweekday=0)
    semanas = []
    for semana in cal.monthdatescalendar(ano, mes):
        dias = []
        for d in semana:
            dias.append(
                {
                    "date": d,
                    "no_mes": d.month == mes,
                    "hoje": d == hoje,
                    "selecionado": d == data_sel,
                    "qtd": contagem.get(d, 0),
                }
            )
        semanas.append(dias)

    if mes == 1:
        ant_ano, ant_mes = ano - 1, 12
    else:
        ant_ano, ant_mes = ano, mes - 1
    if mes == 12:
        prox_ano, prox_mes = ano + 1, 1
    else:
        prox_ano, prox_mes = ano, mes + 1

    meses_pt = (
        "",
        "Janeiro",
        "Fevereiro",
        "Março",
        "Abril",
        "Maio",
        "Junho",
        "Julho",
        "Agosto",
        "Setembro",
        "Outubro",
        "Novembro",
        "Dezembro",
    )

    return render_template(
        "painel/recepcao.html",
        semanas=semanas,
        ano=ano,
        mes=mes,
        mes_nome=meses_pt[mes],
        data_sel=data_sel,
        visitas_dia=visitas_dia,
        ant_ano=ant_ano,
        ant_mes=ant_mes,
        prox_ano=prox_ano,
        prox_mes=prox_mes,
        hoje=hoje,
    )


@painel_bp.route("/visitas")
@tela_requerida("visitas")
def visitas():
    from datetime import date, datetime

    from sqlalchemy import func

    _aplicar_exclusoes_gmail()
    status = (request.args.get("status") or "").strip()
    di_str = (request.args.get("data_inicio") or "").strip()
    df_str = (request.args.get("data_fim") or "").strip()
    q = (request.args.get("q") or "").strip()

    data_inicio = None
    data_fim = None
    try:
        if di_str:
            data_inicio = datetime.strptime(di_str, "%Y-%m-%d").date()
        if df_str:
            data_fim = datetime.strptime(df_str, "%Y-%m-%d").date()
    except ValueError:
        flash("Datas do filtro inválidas.", "warning")

    # Sem datas na URL: usa o intervalo completo da base (ex.: planilha 2019)
    if not di_str and not df_str and not status and not q:
        min_max = db.session.execute(
            select(func.min(Visita.data), func.max(Visita.data)).where(
                Visita.instituicao_id == current_user.instituicao_id
            )
        ).one()
        data_inicio, data_fim = min_max[0], min_max[1]
        if not data_inicio:
            data_fim = date.today()
            data_inicio = date(data_fim.year, max(1, data_fim.month - 2), 1)

    query = select(Visita).where(Visita.instituicao_id == current_user.instituicao_id)
    faixas = current_user.lista_faixas()
    if current_user.papel == "pedagogico" and faixas and not current_user.is_admin:
        query = query.where(Visita.faixa.in_(faixas))
    if status:
        query = query.where(Visita.status == status)
    if data_inicio:
        query = query.where(Visita.data >= data_inicio)
    if data_fim:
        query = query.where(Visita.data <= data_fim)

    lista = db.session.scalars(
        query.order_by(Visita.data.desc(), Visita.hora.desc()).limit(500)
    ).all()

    if q:
        ql = q.lower()
        lista = [
            v
            for v in lista
            if ql in (v.protocolo or "").lower()
            or ql in (v.nome_aluno or "").lower()
            or ql in (v.nome_mae or "").lower()
            or ql in (v.nome_pai or "").lower()
            or ql in (v.telefone_contato or "").lower()
            or (v.responsavel and ql in (v.responsavel.nome or "").lower())
        ]

    opcoes = {
        v.id: membros_disponiveis(
            current_user.instituicao_id, v.data, v.hora, v.faixa, exceto_visita_id=v.id
        )
        for v in lista
        if v.status == "pendente"
    }
    return render_template(
        "painel/visitas.html",
        visitas=lista,
        filtro_status=status,
        filtro_q=q,
        data_inicio=(data_inicio.isoformat() if data_inicio else ""),
        data_fim=(data_fim.isoformat() if data_fim else ""),
        status_opcoes=STATUS_VISITA,
        opcoes_membros=opcoes,
    )


@painel_bp.route("/visitas/exportar.xlsx")
@tela_requerida("visitas")
def visitas_exportar():
    from datetime import datetime

    from flask import send_file

    from app.services.indicadores import exportar_visitas_excel

    status = (request.args.get("status") or "").strip()
    di_str = (request.args.get("data_inicio") or "").strip()
    df_str = (request.args.get("data_fim") or "").strip()
    q = (request.args.get("q") or "").strip()

    data_inicio = data_fim = None
    try:
        if di_str:
            data_inicio = datetime.strptime(di_str, "%Y-%m-%d").date()
        if df_str:
            data_fim = datetime.strptime(df_str, "%Y-%m-%d").date()
    except ValueError:
        flash("Datas inválidas para exportação.", "warning")
        return redirect(url_for("painel.visitas"))

    query = select(Visita).where(Visita.instituicao_id == current_user.instituicao_id)
    faixas = current_user.lista_faixas()
    if current_user.papel == "pedagogico" and faixas and not current_user.is_admin:
        query = query.where(Visita.faixa.in_(faixas))
    if status:
        query = query.where(Visita.status == status)
    if data_inicio:
        query = query.where(Visita.data >= data_inicio)
    if data_fim:
        query = query.where(Visita.data <= data_fim)

    lista = db.session.scalars(
        query.order_by(Visita.data.desc(), Visita.hora.desc()).limit(2000)
    ).all()
    if q:
        ql = q.lower()
        lista = [
            v
            for v in lista
            if ql in (v.protocolo or "").lower()
            or ql in (v.nome_aluno or "").lower()
            or ql in (v.nome_mae or "").lower()
            or ql in (v.nome_pai or "").lower()
        ]

    try:
        bio = exportar_visitas_excel(lista)
    except RuntimeError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("painel.visitas"))
    nome = f"visitas_{di_str or 'inicio'}_{df_str or 'fim'}.xlsx"
    return send_file(
        bio,
        as_attachment=True,
        download_name=nome,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@painel_bp.route("/visitas/<int:visita_id>/resultado", methods=["GET", "POST"])
@tela_qualquer("visitas", "visita_editar")
def visita_resultado(visita_id: int):
    from app.services.visitas import aplicar_resultado

    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))

    if request.method == "POST":
        aplicar_resultado(visita, _dados_resultado_form(request.form))
        visita.atendido_por_id = current_user.id
        db.session.commit()
        flash(f"Resultado da visita {visita.protocolo} salvo.", "success")
        return redirect(url_for("painel.visitas", **_filtros_redirect()))

    return render_template(
        "painel/visita_resultado.html",
        visita=visita,
        presentes=PRESENTES,
        resultados=RESULTADOS,
    )


@painel_bp.route("/indicadores")
@tela_requerida("indicadores")
def indicadores():
    from datetime import date, datetime

    from sqlalchemy import func

    from app.services.indicadores import montar_indicadores

    hoje = date.today()
    di_str = (request.args.get("data_inicio") or "").strip()
    df_str = (request.args.get("data_fim") or "").strip()

    # Sem filtro: usa o intervalo real das visitas da instituição
    min_max = db.session.execute(
        select(func.min(Visita.data), func.max(Visita.data)).where(
            Visita.instituicao_id == current_user.instituicao_id
        )
    ).one()
    min_data, max_data = min_max[0], min_max[1]

    try:
        if di_str:
            data_inicio = datetime.strptime(di_str, "%Y-%m-%d").date()
        elif min_data:
            data_inicio = min_data
        else:
            data_inicio = date(hoje.year, hoje.month, 1)

        if df_str:
            data_fim = datetime.strptime(df_str, "%Y-%m-%d").date()
        elif max_data:
            data_fim = max_data
        else:
            data_fim = hoje
    except ValueError:
        flash("Período inválido.", "warning")
        data_inicio = min_data or date(hoje.year, hoje.month, 1)
        data_fim = max_data or hoje

    query = select(Visita).where(
        Visita.instituicao_id == current_user.instituicao_id,
        Visita.data >= data_inicio,
        Visita.data <= data_fim,
    )
    faixas = current_user.lista_faixas()
    if current_user.papel == "pedagogico" and faixas and not current_user.is_admin:
        query = query.where(Visita.faixa.in_(faixas))

    lista = db.session.scalars(query.order_by(Visita.data, Visita.hora)).all()
    ind = montar_indicadores(lista)

    def _barras(labels, valores):
        pares = list(zip(labels or [], valores or []))
        mx = max((v for _, v in pares), default=0) or 1
        return [
            {"label": lab, "valor": val, "pct": round(100.0 * val / mx, 1)}
            for lab, val in pares
        ]

    graficos = {
        "series": _barras(ind["por_serie_labels"], ind["por_serie_valores"]),
        "resultado": _barras(ind["por_resultado_labels"], ind["por_resultado_valores"]),
        "aceite": _barras(ind["motivos_aceite_labels"], ind["motivos_aceite_valores"]),
        "recusa": _barras(ind["motivos_recusa_labels"], ind["motivos_recusa_valores"]),
        "pontos": _barras(ind["pontos_labels"], ind["pontos_valores"]),
        "status": _barras(ind["status_labels"], ind["status_valores"]),
    }
    return render_template(
        "painel/indicadores.html",
        ind=ind,
        graficos=graficos,
        data_inicio=data_inicio.isoformat(),
        data_fim=data_fim.isoformat(),
        total_geral=db.session.scalar(
            select(func.count())
            .select_from(Visita)
            .where(Visita.instituicao_id == current_user.instituicao_id)
        )
        or 0,
    )


def _filtros_redirect() -> dict:
    args = {}
    for k in ("status", "data_inicio", "data_fim", "q"):
        v = (request.args.get(k) or request.form.get(k) or "").strip()
        if v:
            args[k] = v
    return args


@painel_bp.route("/visitas/<int:visita_id>/confirmar", methods=["POST"])
@tela_qualquer("painel", "visitas")
def confirmar(visita_id: int):
    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))
    if visita.status not in ("pendente",):
        flash("Só é possível confirmar visitas pendentes.", "warning")
        return redirect(url_for("painel.visitas"))

    ids = [int(x) for x in request.form.getlist("membro_equipe_ids") if str(x).isdigit()]
    unico = request.form.get("membro_equipe_id", type=int)
    if unico and unico not in ids:
        ids.append(unico)

    if not ids:
        flash("Escolha ao menos uma pessoa da equipe para receber a família.", "warning")
        return redirect(request.referrer or url_for("painel.dashboard"))

    membros = carregar_membros_por_ids(current_user.instituicao_id, ids)
    if len(membros) != len(set(ids)):
        flash("Um ou mais membros da equipe são inválidos.", "danger")
        return redirect(request.referrer or url_for("painel.dashboard"))

    for membro in membros:
        setores = membro.lista_setores()
        if setores and visita.faixa not in setores:
            flash(
                f"{membro.nome} não atende o setor «{visita.faixa_rotulo}». Ajuste a seleção.",
                "warning",
            )
            return redirect(request.referrer or url_for("painel.dashboard"))
        if membro_ocupado(membro.id, visita.data, visita.hora, exceto_visita_id=visita.id):
            flash(
                f"{membro.nome} já está designado(a) para outra visita em "
                f"{visita.data.strftime('%d/%m/%Y')} às {visita.hora.strftime('%H:%M')}.",
                "warning",
            )
            return redirect(request.referrer or url_for("painel.dashboard"))

    # Bloqueia se a agenda Gmail já tiver compromisso no horário
    try:
        from app.services.gmail_calendar import horario_ocupado_gmail, obter_config

        gcfg = obter_config(current_user.instituicao_id)
        if gcfg.ativo and gcfg.refresh_token:
            emails_check = [
                m.email_outlook.strip().lower()
                for m in membros
                if m.tem_agenda_email
            ]
            conta = (gcfg.conta_teste or "").strip().lower()
            if conta and conta not in emails_check:
                emails_check.append(conta)
            conflitos = horario_ocupado_gmail(
                current_user.instituicao_id,
                emails_check,
                visita.data,
                visita.hora,
            )
            if conflitos:
                c = conflitos[0]
                ini = c["inicio"].strftime("%H:%M") if c.get("inicio") else "?"
                fim = c["fim"].strftime("%H:%M") if c.get("fim") else "?"
                flash(
                    f"Agenda Gmail ocupada ({c.get('email')}): «{c.get('motivo')}» "
                    f"das {ini} às {fim}. Escolha outro horário ou outra pessoa.",
                    "warning",
                )
                return redirect(request.referrer or url_for("painel.dashboard"))
    except Exception as exc:
        current_app.logger.warning("Checagem Gmail freeBusy falhou: %s", exc)

    visita.status = "confirmada"
    visita.definir_membros(membros)
    visita.limpar_alerta_ausencia_gmail()
    visita.limpar_solicitacao_cancelamento()
    visita.atendido_por_id = current_user.id
    db.session.commit()
    nomes = ", ".join(m.nome for m in membros)
    flash(f"Visita {visita.protocolo} confirmada. Quem recebe: {nomes}.", "success")
    try:
        from app.services.auditoria import registrar_log

        registrar_log(
            "visita_confirmada",
            entidade="visita",
            entidade_id=visita.id,
            protocolo=visita.protocolo,
            resumo=f"Confirmada — recebe: {nomes}",
        )
    except Exception:
        pass
    _sync_gmail_visita(visita)
    return redirect(url_for("painel.visitas", status="confirmada"))


@painel_bp.route("/visitas/<int:visita_id>/recusar", methods=["POST"])
@tela_qualquer("painel", "visitas")
def recusar(visita_id: int):
    from datetime import datetime

    from app.services.auditoria import registrar_log

    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))

    if visita.status == "confirmada" and not current_user.pode_baixar_confirmada():
        visita.cancelamento_solicitado = True
        visita.cancelamento_solicitado_em = datetime.utcnow()
        visita.cancelamento_solicitado_por_id = current_user.id
        visita.cancelamento_motivo = "Solicitação de recusa/baixa pela recepção"
        db.session.commit()
        registrar_log(
            "visita_baixa_solicitada",
            entidade="visita",
            entidade_id=visita.id,
            protocolo=visita.protocolo,
            resumo=f"Baixa solicitada (de confirmada) por {current_user.nome}",
            detalhes={"destino": "recusada"},
        )
        flash(
            f"Visita {visita.protocolo}: solicitação de baixa registrada. "
            "A visita permanece confirmada até um gestor (Direção/Coordenação) autorizar. "
            "Cobre o gestor para efetuar a baixa.",
            "warning",
        )
        return redirect(url_for("painel.visitas"))

    ant = visita.status
    visita.status = "recusada"
    visita.limpar_membros()
    visita.limpar_solicitacao_cancelamento()
    visita.atendido_por_id = current_user.id
    db.session.commit()
    _sync_gmail_visita(visita, remover=True)
    registrar_log(
        "visita_recusada",
        entidade="visita",
        entidade_id=visita.id,
        protocolo=visita.protocolo,
        resumo=f"Status {ant} → recusada",
    )
    flash(f"Visita {visita.protocolo} recusada. O horário foi liberado.", "info")
    return redirect(url_for("painel.visitas"))


@painel_bp.route("/visitas/<int:visita_id>/cancelar", methods=["POST"])
@tela_qualquer("painel", "visitas")
def cancelar(visita_id: int):
    """Cancela visita. Confirmada: só gestor/admin; recepção solicita autorização."""
    from datetime import datetime

    from app.services.auditoria import registrar_log

    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))
    if visita.status not in ("pendente", "confirmada"):
        flash("Esta visita não pode ser cancelada.", "warning")
        return redirect(url_for("painel.visitas"))

    # Confirmada → só gestor efetiva; demais solicitam
    if visita.status == "confirmada" and not current_user.pode_baixar_confirmada():
        visita.cancelamento_solicitado = True
        visita.cancelamento_solicitado_em = datetime.utcnow()
        visita.cancelamento_solicitado_por_id = current_user.id
        visita.cancelamento_motivo = (
            request.form.get("motivo") or "Solicitação de cancelamento pela equipe"
        )[:255]
        db.session.commit()
        registrar_log(
            "visita_baixa_solicitada",
            entidade="visita",
            entidade_id=visita.id,
            protocolo=visita.protocolo,
            resumo=f"Cancelamento solicitado por {current_user.nome} — aguardando gestor",
            detalhes={"motivo": visita.cancelamento_motivo},
        )
        flash(
            f"Visita {visita.protocolo} marcada para cancelamento. "
            "Permanece confirmada até um gestor autorizar a baixa. "
            "Avise a Direção/Coordenação para autorizar.",
            "warning",
        )
        return redirect(request.referrer or url_for("painel.dashboard"))

    ant = visita.status
    visita.status = "cancelada"
    visita.limpar_membros()
    visita.limpar_solicitacao_cancelamento()
    visita.atendido_por_id = current_user.id
    db.session.commit()
    _sync_gmail_visita(visita, remover=True)
    registrar_log(
        "visita_cancelada",
        entidade="visita",
        entidade_id=visita.id,
        protocolo=visita.protocolo,
        resumo=f"Status {ant} → cancelada (autorizado por {current_user.nome})",
    )
    flash(f"Visita {visita.protocolo} cancelada. Horário e equipe liberados.", "success")
    return redirect(url_for("painel.visitas"))


@painel_bp.route("/visitas/<int:visita_id>/autorizar-baixa", methods=["POST"])
@tela_qualquer("painel", "visitas")
def autorizar_baixa(visita_id: int):
    """Gestor autoriza cancelamento solicitado pela recepção."""
    from app.services.auditoria import registrar_log

    if not current_user.pode_baixar_confirmada():
        flash("Somente gestor (Direção/Coordenação) ou admin pode autorizar a baixa.", "danger")
        return redirect(url_for("painel.dashboard"))

    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.dashboard"))
    if visita.status != "confirmada" or not visita.cancelamento_solicitado:
        flash("Não há solicitação de baixa pendente para esta visita.", "warning")
        return redirect(url_for("painel.dashboard"))

    solicitante = (
        visita.cancelamento_solicitado_por.nome
        if visita.cancelamento_solicitado_por
        else "—"
    )
    visita.status = "cancelada"
    visita.limpar_membros()
    visita.limpar_solicitacao_cancelamento()
    visita.atendido_por_id = current_user.id
    db.session.commit()
    _sync_gmail_visita(visita, remover=True)
    registrar_log(
        "visita_baixa_autorizada",
        entidade="visita",
        entidade_id=visita.id,
        protocolo=visita.protocolo,
        resumo=f"Baixa autorizada por {current_user.nome} (solicitado por {solicitante})",
    )
    flash(f"Baixa autorizada. Visita {visita.protocolo} cancelada.", "success")
    return redirect(url_for("painel.dashboard"))


@painel_bp.route("/visitas/<int:visita_id>/recusar-baixa", methods=["POST"])
@tela_qualquer("painel", "visitas")
def recusar_baixa(visita_id: int):
    from app.services.auditoria import registrar_log

    if not current_user.pode_baixar_confirmada():
        flash("Somente gestor pode recusar a solicitação de baixa.", "danger")
        return redirect(url_for("painel.dashboard"))
    visita = _visita_acessivel(visita_id)
    if not visita or not visita.cancelamento_solicitado:
        flash("Solicitação não encontrada.", "warning")
        return redirect(url_for("painel.dashboard"))
    visita.limpar_solicitacao_cancelamento()
    db.session.commit()
    registrar_log(
        "visita_baixa_recusada",
        entidade="visita",
        entidade_id=visita.id,
        protocolo=visita.protocolo,
        resumo=f"Solicitação de baixa recusada por {current_user.nome}",
    )
    flash(
        f"Solicitação de baixa da visita {visita.protocolo} foi recusada. "
        "A visita permanece confirmada.",
        "info",
    )
    return redirect(url_for("painel.dashboard"))


@painel_bp.route("/equipe")
@tela_requerida("equipe")
def equipe():
    membros = db.session.scalars(
        select(MembroEquipe)
        .where(MembroEquipe.instituicao_id == current_user.instituicao_id)
        .order_by(MembroEquipe.nome)
    ).all()
    return render_template(
        "painel/equipe.html",
        membros=membros,
        papeis=PAPEIS,
        faixas=FAIXAS,
    )


@painel_bp.route("/equipe/novo", methods=["POST"])
@tela_requerida("equipe")
def equipe_novo():
    nome = (request.form.get("nome") or "").strip()
    cargo = (request.form.get("cargo") or "pedagogico").strip()
    setores = request.form.getlist("setores")
    if len(nome) < 2:
        flash("Informe o nome do membro.", "warning")
        return redirect(url_for("painel.equipe"))
    if cargo not in dict(PAPEIS):
        cargo = "secretaria"
    m = MembroEquipe(
        instituicao_id=current_user.instituicao_id,
        nome=nome,
        cargo=cargo,
        setores=",".join(setores),
        email_outlook=(request.form.get("email_outlook") or "").strip().lower()[:255],
        ativo=True,
    )
    db.session.add(m)
    db.session.commit()
    flash(f"{m.nome} cadastrado(a) na equipe.", "success")
    return redirect(url_for("painel.equipe"))


@painel_bp.route("/equipe/<int:membro_id>/outlook", methods=["POST"])
@tela_requerida("equipe")
def equipe_outlook(membro_id: int):
    m = db.session.get(MembroEquipe, membro_id)
    if not m or m.instituicao_id != current_user.instituicao_id:
        flash("Membro não encontrado.", "danger")
        return redirect(url_for("painel.equipe"))
    email = (request.form.get("email_outlook") or "").strip().lower()[:255]
    if email and "@" not in email:
        flash("E-mail Outlook inválido.", "warning")
        return redirect(url_for("painel.equipe"))
    m.email_outlook = email
    db.session.commit()
    flash(f"E-mail Outlook de {m.nome} atualizado.", "success")
    return redirect(request.referrer or url_for("painel.equipe"))


@painel_bp.route("/equipe/<int:membro_id>/toggle", methods=["POST"])
@tela_requerida("equipe")
def equipe_toggle(membro_id: int):
    m = db.session.get(MembroEquipe, membro_id)
    if not m or m.instituicao_id != current_user.instituicao_id:
        flash("Membro não encontrado.", "danger")
        return redirect(url_for("painel.equipe"))
    m.ativo = not m.ativo
    db.session.commit()
    flash(
        f"{m.nome} {'ativado(a)' if m.ativo else 'desativado(a)'} para direcionamento.",
        "success",
    )
    return redirect(url_for("painel.equipe"))



def _dados_solicitacao_form(form) -> dict:
    return {
        "nome_aluno": form.get("nome_aluno") or "",
        "nome_mae": form.get("nome_mae") or "",
        "nome_pai": form.get("nome_pai") or "",
        "telefone_contato": form.get("telefone_contato") or form.get("telefone") or "",
        "serie_pretendida": form.get("serie_pretendida") or "",
        "periodo_pretendido": form.get("periodo_pretendido") or "",
        "ano_pretendido": form.get("ano_pretendido") or "",
        "unidade": form.get("unidade") or "",
        "data_nascimento": form.get("data_nascimento") or "",
        "idade_aluno": form.get("idade_aluno") or "",
        "origem_contato": form.get("origem_contato") or "",
        "observacao": form.get("observacao") or "",
        "faixa": form.get("faixa") or "",
    }


def _dados_resultado_form(form) -> dict:
    return {
        "presente": form.get("presente") or "",
        "data_reserva": form.get("data_reserva") or "",
        "posicao": form.get("posicao") or "",
        "resultado": form.get("resultado") or "",
        "motivo_aceite": form.get("motivo_aceite") or "",
        "motivo_desistencia": form.get("motivo_desistencia") or "",
        "pontos_melhoria": form.get("pontos_melhoria") or "",
    }


def _ctx_visita_form(**extra):
    from datetime import date

    ano = date.today().year
    ctx = {
        "series": SERIES_PRETENDIDAS,
        "periodos": PERIODOS,
        "unidades": UNIDADES,
        "origens": ORIGENS_CONTATO,
        "presentes": PRESENTES,
        "resultados": RESULTADOS,
        "anos": [str(ano), str(ano + 1), str(ano + 2)],
    }
    ctx.update(extra)
    return ctx


@painel_bp.route("/visitas/nova", methods=["GET", "POST"])
@tela_requerida("visita_editar")
def visita_nova():
    from datetime import date, datetime

    from app.models import Responsavel
    from app.services.visitas import criar_visita

    faixas = _faixas_permitidas()
    if request.method == "POST":
        try:
            data_v = datetime.strptime(request.form.get("data") or "", "%Y-%m-%d").date()
            hora_v = datetime.strptime(request.form.get("hora") or "", "%H:%M").time()
            dados = _dados_solicitacao_form(request.form)
            if dados["faixa"] and dados["faixa"] not in dict(faixas):
                raise ValueError("Segmento não permitido para o seu perfil.")

            email = (request.form.get("email") or "").strip().lower()
            nome = (request.form.get("nome_responsavel") or "").strip()
            telefone = (request.form.get("telefone") or dados["telefone_contato"] or "").strip()
            if "@" not in email or len(nome) < 2:
                raise ValueError("Informe nome e e-mail do responsável.")
            if len((dados.get("nome_aluno") or "").strip()) < 2:
                raise ValueError("Informe o nome da criança.")

            resp = Responsavel.query.filter_by(email=email).first()
            if not resp:
                resp = Responsavel(nome=nome, email=email, telefone=telefone)
                resp.set_senha("visita" + email[:4])
                db.session.add(resp)
                db.session.flush()
            else:
                resp.nome = nome or resp.nome
                if telefone:
                    resp.telefone = telefone

            # Agendamento interno sempre começa pendente (confirmação sobe ao Gmail)
            status = "pendente"
            ids = [int(x) for x in request.form.getlist("membro_equipe_ids") if str(x).isdigit()]
            membros = []
            if ids:
                membros = carregar_membros_por_ids(current_user.instituicao_id, ids)
                if len(membros) != len(set(ids)):
                    raise ValueError("Um ou mais membros da equipe são inválidos.")
                for m in membros:
                    if membro_ocupado(m.id, data_v, hora_v):
                        raise ValueError(f"{m.nome} já está ocupado(a) neste horário.")

            visita = criar_visita(
                instituicao_id=current_user.instituicao_id,
                responsavel_id=resp.id,
                data_visita=data_v,
                hora_visita=hora_v,
                dados_solicitacao=dados,
                status=status,
                membros=membros,
                atendido_por_id=current_user.id,
            )
        except ValueError as exc:
            flash(str(exc), "warning")
            return redirect(url_for("painel.visita_nova"))
        except Exception:
            flash("Não foi possível criar a visita. Verifique os dados.", "danger")
            return redirect(url_for("painel.visita_nova"))

        flash(
            f"Visita {visita.protocolo} criada como pendente. "
            "A equipe ainda precisa confirmar a presença (quem recebe). "
            "Enquanto isso o horário fica reservado na agenda escolar.",
            "success",
        )
        try:
            from app.services.auditoria import registrar_log

            registrar_log(
                "visita_criada",
                entidade="visita",
                entidade_id=visita.id,
                protocolo=visita.protocolo,
                resumo=f"Visita criada (pendente) por {current_user.nome}",
                detalhes={
                    "data": str(visita.data),
                    "hora": str(visita.hora),
                    "origem": "painel",
                    "papel": current_user.papel,
                },
            )
        except Exception:
            pass
        if current_user.tem_acesso("recepcao") and not current_user.tem_acesso("painel"):
            return redirect(url_for("painel.recepcao"))
        return redirect(url_for("painel.visitas"))

    membros = (
        MembroEquipe.query.filter_by(
            instituicao_id=current_user.instituicao_id, ativo=True
        )
        .order_by(MembroEquipe.nome)
        .all()
    )
    return render_template(
        "painel/visita_form.html",
        **_ctx_visita_form(
            modo="nova",
            visita=None,
            faixas=faixas,
            status_opcoes=STATUS_VISITA,
            hoje=date.today().isoformat(),
            membros=membros,
            membros_sel=set(),
        ),
    )


@painel_bp.route("/visitas/<int:visita_id>/editar", methods=["GET", "POST"])
@tela_requerida("visita_editar")
def visita_editar(visita_id: int):
    from datetime import datetime

    from app.services.visitas import atualizar_visita, horarios_disponiveis

    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))

    faixas = _faixas_permitidas()
    if request.method == "POST":
        try:
            data_v = datetime.strptime(request.form.get("data") or "", "%Y-%m-%d").date()
            hora_v = datetime.strptime(request.form.get("hora") or "", "%H:%M").time()
            dados = _dados_solicitacao_form(request.form)
            if dados["faixa"] and dados["faixa"] not in dict(faixas):
                raise ValueError("Segmento não permitido para o seu perfil.")
            status = (request.form.get("status") or visita.status).strip()
            status_ant = visita.status
            if (
                status_ant == "confirmada"
                and status != "confirmada"
                and not current_user.pode_baixar_confirmada()
            ):
                from datetime import datetime as dt

                from app.services.auditoria import registrar_log

                visita.cancelamento_solicitado = True
                visita.cancelamento_solicitado_em = dt.utcnow()
                visita.cancelamento_solicitado_por_id = current_user.id
                visita.cancelamento_motivo = (
                    f"Tentativa de alterar status para «{status}» — aguardando gestor"
                )[:255]
                db.session.commit()
                registrar_log(
                    "visita_baixa_solicitada",
                    entidade="visita",
                    entidade_id=visita.id,
                    protocolo=visita.protocolo,
                    resumo=f"Alteração de status bloqueada; solicitada baixa ({status_ant}→{status})",
                )
                flash(
                    "Visita confirmada: só um gestor pode alterar o status. "
                    "Solicitação de baixa registrada — cobre a Direção/Coordenação.",
                    "warning",
                )
                return redirect(url_for("painel.visita_editar", visita_id=visita.id))

            ids = [int(x) for x in request.form.getlist("membro_equipe_ids") if str(x).isdigit()]
            membros = None
            if status in ("pendente", "confirmada"):
                membros = carregar_membros_por_ids(current_user.instituicao_id, ids)
                if status == "confirmada" and not membros:
                    raise ValueError("Visita confirmada precisa de quem recebe.")
                for m in membros:
                    if membro_ocupado(m.id, data_v, hora_v, exceto_visita_id=visita.id):
                        raise ValueError(f"{m.nome} já está ocupado(a) neste horário.")
            elif status == "realizada":
                membros = carregar_membros_por_ids(current_user.instituicao_id, ids) if ids else list(visita.membros_lista)
            else:
                membros = []

            if visita.responsavel:
                nome_r = (request.form.get("nome_responsavel") or "").strip()
                tel_r = (request.form.get("telefone") or "").strip()
                if nome_r:
                    visita.responsavel.nome = nome_r
                if tel_r:
                    visita.responsavel.telefone = tel_r

            atualizar_visita(
                visita,
                data_visita=data_v,
                hora_visita=hora_v,
                dados_solicitacao=dados,
                status=status,
                membros=membros,
            )
            visita.atendido_por_id = current_user.id
            db.session.commit()
        except ValueError as exc:
            flash(str(exc), "warning")
            return redirect(url_for("painel.visita_editar", visita_id=visita.id))
        except Exception:
            flash("Não foi possível salvar as alterações.", "danger")
            return redirect(url_for("painel.visita_editar", visita_id=visita.id))

        flash(f"Visita {visita.protocolo} atualizada.", "success")
        try:
            from app.services.auditoria import registrar_log

            registrar_log(
                "visita_atualizada",
                entidade="visita",
                entidade_id=visita.id,
                protocolo=visita.protocolo,
                resumo=f"Visita editada — status {visita.status}",
                detalhes={"status": visita.status, "data": str(visita.data), "hora": str(visita.hora)},
            )
        except Exception:
            pass
        if visita.status == "confirmada":
            _sync_gmail_visita(visita)
        elif visita.status in ("cancelada", "recusada"):
            visita.limpar_solicitacao_cancelamento()
            db.session.commit()
            _sync_gmail_visita(visita, remover=True)
        return redirect(url_for("painel.visitas"))

    membros = membros_disponiveis(
        current_user.instituicao_id,
        visita.data,
        visita.hora,
        visita.faixa,
        exceto_visita_id=visita.id,
    )
    for m in visita.membros_lista:
        if m not in membros:
            membros = [m] + list(membros)

    return render_template(
        "painel/visita_form.html",
        **_ctx_visita_form(
            modo="editar",
            visita=visita,
            faixas=faixas,
            status_opcoes=STATUS_VISITA,
            hoje=visita.data.isoformat(),
            membros=membros,
            membros_sel={m.id for m in visita.membros_lista},
            horarios=horarios_disponiveis(
                current_user.instituicao_id, visita.data, exceto_visita_id=visita.id
            ),
        ),
    )


@painel_bp.route("/horarios.json")
@tela_requerida("visita_editar")
def horarios_json():
    from datetime import datetime

    from flask import jsonify

    from app.services.visitas import horarios_disponiveis

    data_str = request.args.get("data") or ""
    exceto = request.args.get("exceto", type=int)
    try:
        dia = datetime.strptime(data_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"ok": False, "horarios": []})
    return jsonify(
        {
            "ok": True,
            "horarios": horarios_disponiveis(
                current_user.instituicao_id, dia, exceto_visita_id=exceto
            ),
        }
    )


@painel_bp.route("/gmail")
@tela_requerida("gmail")
def gmail():
    from app.services.gmail_calendar import PASSOS_GMAIL, montar_url_autorizacao, status_integracao

    st = status_integracao(current_user.instituicao_id)
    passo_ativo = (request.args.get("passo") or "").strip()
    if passo_ativo not in {p["id"] for p in PASSOS_GMAIL}:
        ok = set(st["passos_ok"])
        passo_ativo = next(
            (p["id"] for p in PASSOS_GMAIL if p["id"] not in ok),
            PASSOS_GMAIL[-1]["id"],
        )
    return render_template(
        "painel/gmail.html",
        passos=PASSOS_GMAIL,
        passo_ativo=passo_ativo,
        st=st,
        cfg=st["cfg"],
        auth_url=montar_url_autorizacao(current_user.instituicao_id),
    )


@painel_bp.route("/gmail/reservas")
@tela_requerida("gmail")
def gmail_reservas():
    """Lista dias/compromissos já reservados no Gmail (conta conectada + equipe)."""
    from datetime import date, timedelta

    from app.services.gmail_calendar import montar_reservas_gmail

    _aplicar_exclusoes_gmail()
    hoje = date.today()
    de_raw = (request.args.get("de") or "").strip()
    ate_raw = (request.args.get("ate") or "").strip()
    try:
        data_ini = date.fromisoformat(de_raw) if de_raw else hoje
    except ValueError:
        data_ini = hoje
    try:
        data_fim = date.fromisoformat(ate_raw) if ate_raw else (hoje + timedelta(days=60))
    except ValueError:
        data_fim = hoje + timedelta(days=60)

    agenda = montar_reservas_gmail(
        current_user.instituicao_id, data_ini=data_ini, data_fim=data_fim
    )
    resp = render_template(
        "painel/gmail_reservas.html",
        agenda=agenda,
        data_ini=data_ini,
        data_fim=data_fim,
        refresh_segundos=30,
    )
    from flask import make_response

    out = make_response(resp)
    out.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    out.headers["Pragma"] = "no-cache"
    return out


@painel_bp.route("/auditoria")
@tela_requerida("auditoria")
def auditoria():
    from app.services.auditoria import listar_logs

    logs = listar_logs(current_user.instituicao_id, limite=300)
    return render_template("painel/auditoria.html", logs=logs)


@painel_bp.route("/gmail/salvar", methods=["POST"])
@tela_requerida("gmail")
def gmail_salvar():
    from app.services.gmail_calendar import salvar_credenciais

    salvar_credenciais(
        current_user.instituicao_id,
        client_id=request.form.get("client_id") or "",
        redirect_uri=request.form.get("redirect_uri") or None,
        ativo=request.form.get("ativo") == "1",
        sincronizar_ao_confirmar=request.form.get("sincronizar_ao_confirmar") == "1",
    )
    flash("Credenciais Google salvas.", "success")
    return redirect(url_for("painel.gmail", passo="4"))


@painel_bp.route("/gmail/passo/<passo_id>", methods=["POST"])
@tela_requerida("gmail")
def gmail_passo(passo_id: str):
    from app.services.gmail_calendar import PASSOS_GMAIL, marcar_passo_manual

    ids = {p["id"] for p in PASSOS_GMAIL}
    if passo_id not in ids:
        flash("Passo inválido.", "warning")
        return redirect(url_for("painel.gmail"))
    ok = request.form.get("ok") == "1"
    marcar_passo_manual(current_user.instituicao_id, passo_id, ok)
    flash(
        f"Passo {passo_id} marcado como {'concluído' if ok else 'pendente'}.",
        "success",
    )
    return redirect(url_for("painel.gmail", passo=passo_id))


@painel_bp.route("/gmail/testar", methods=["POST"])
@tela_requerida("gmail")
def gmail_testar():
    from app.services.gmail_calendar import testar_configuracao

    result = testar_configuracao(current_user.instituicao_id)
    flash(result["mensagem"], "success" if result["ok"] else "warning")
    return redirect(url_for("painel.gmail", passo="6"))


@painel_bp.route("/gmail/conectar")
@tela_requerida("gmail")
def gmail_conectar():
    from app.services.gmail_calendar import montar_url_autorizacao

    url = montar_url_autorizacao(current_user.instituicao_id)
    if not url:
        flash(
            "Preencha Client ID e GOOGLE_CLIENT_SECRET (passo 4) antes de conectar.",
            "warning",
        )
        return redirect(url_for("painel.gmail", passo="4"))
    return redirect(url)


@painel_bp.route("/gmail/callback")
@tela_requerida("gmail")
def gmail_callback():
    from app.services.gmail_calendar import trocar_code_por_tokens

    erro = request.args.get("error_description") or request.args.get("error")
    if erro:
        flash(f"Google: {erro}", "danger")
        return redirect(url_for("painel.gmail", passo="5"))
    code = request.args.get("code")
    if not code:
        flash("Callback sem código de autorização.", "warning")
        return redirect(url_for("painel.gmail", passo="5"))
    result = trocar_code_por_tokens(current_user.instituicao_id, code)
    flash(result["mensagem"], "success" if result["ok"] else "danger")
    return redirect(url_for("painel.gmail", passo="6" if result["ok"] else "5"))


@painel_bp.route("/outlook")
@tela_requerida("outlook")
def outlook():
    from app.services.outlook import PASSOS_OUTLOOK, status_integracao

    st = status_integracao(current_user.instituicao_id)
    passo_ativo = (request.args.get("passo") or "").strip()
    if passo_ativo not in {p["id"] for p in PASSOS_OUTLOOK}:
        # primeiro passo incompleto
        ok = set(st["passos_ok"])
        passo_ativo = next(
            (p["id"] for p in PASSOS_OUTLOOK if p["id"] not in ok),
            PASSOS_OUTLOOK[-1]["id"],
        )
    return render_template(
        "painel/outlook.html",
        passos=PASSOS_OUTLOOK,
        passo_ativo=passo_ativo,
        st=st,
        cfg=st["cfg"],
    )


@painel_bp.route("/outlook/salvar", methods=["POST"])
@tela_requerida("outlook")
def outlook_salvar():
    from app.services.outlook import salvar_credenciais

    ativo = request.form.get("ativo") == "1"
    salvar_credenciais(
        current_user.instituicao_id,
        tenant_id=request.form.get("tenant_id") or "",
        client_id=request.form.get("client_id") or "",
        redirect_uri=request.form.get("redirect_uri") or None,
        ativo=ativo,
    )
    flash("Credenciais Outlook salvas.", "success")
    return redirect(url_for("painel.outlook", passo="4"))


@painel_bp.route("/outlook/passo/<passo_id>", methods=["POST"])
@tela_requerida("outlook")
def outlook_passo(passo_id: str):
    from app.services.outlook import PASSOS_OUTLOOK, marcar_passo_manual

    ids = {p["id"] for p in PASSOS_OUTLOOK}
    if passo_id not in ids:
        flash("Passo inválido.", "warning")
        return redirect(url_for("painel.outlook"))
    ok = request.form.get("ok") == "1"
    marcar_passo_manual(current_user.instituicao_id, passo_id, ok)
    flash(
        f"Passo {passo_id} marcado como {'concluído' if ok else 'pendente'}.",
        "success",
    )
    return redirect(url_for("painel.outlook", passo=passo_id))


@painel_bp.route("/outlook/testar", methods=["POST"])
@tela_requerida("outlook")
def outlook_testar():
    from app.services.outlook import testar_configuracao

    result = testar_configuracao(current_user.instituicao_id)
    flash(result["mensagem"], "success" if result["ok"] else "warning")
    return redirect(url_for("painel.outlook", passo="6"))


@painel_bp.route("/outlook/callback")
@tela_requerida("outlook")
def outlook_callback():
    """URI de redirecionamento OAuth (preparada para login delegado futuro)."""
    erro = request.args.get("error_description") or request.args.get("error")
    if erro:
        flash(f"Retorno Azure: {erro}", "danger")
    else:
        flash(
            "Callback Outlook recebido. Quando o login delegado estiver ativo, "
            "o código de autorização será trocado por token aqui.",
            "info",
        )
    return redirect(url_for("painel.outlook", passo="6"))


@painel_bp.route("/acessos")
@tela_requerida("acessos")
def acessos():
    usuarios = (
        Usuario.query.filter_by(instituicao_id=current_user.instituicao_id)
        .order_by(Usuario.nome)
        .all()
    )
    return render_template(
        "painel/acessos.html",
        usuarios=usuarios,
        telas=TELAS,
    )


@painel_bp.route("/acessos/<int:usuario_id>", methods=["POST"])
@tela_requerida("acessos")
def acessos_salvar(usuario_id: int):
    alvo = db.session.get(Usuario, usuario_id)
    if not alvo or alvo.instituicao_id != current_user.instituicao_id:
        flash("Usuário não encontrado.", "danger")
        return redirect(url_for("painel.acessos"))

    if alvo.is_admin and alvo.id != current_user.id and not current_user.is_admin:
        flash("Somente administradores alteram outro administrador.", "warning")
        return redirect(url_for("painel.acessos"))

    chaves = {k for k, _ in TELAS}
    selecionadas = [
        t for t in request.form.getlist("telas") if t in chaves
    ]
    if not selecionadas:
        flash("Selecione ao menos uma tela para o usuário.", "warning")
        return redirect(url_for("painel.acessos"))

    # Admin do sistema sempre mantém controle de acessos
    if alvo.is_admin and "acessos" not in selecionadas:
        selecionadas.append("acessos")

    alvo.acessos = ",".join(selecionadas)
    db.session.commit()
    flash(f"Acessos de {alvo.nome} atualizados.", "success")
    return redirect(url_for("painel.acessos"))


@painel_bp.route("/acessos/<int:usuario_id>/padrao", methods=["POST"])
@tela_requerida("acessos")
def acessos_padrao(usuario_id: int):
    from app.models import ACESSOS_PADRAO

    alvo = db.session.get(Usuario, usuario_id)
    if not alvo or alvo.instituicao_id != current_user.instituicao_id:
        flash("Usuário não encontrado.", "danger")
        return redirect(url_for("painel.acessos"))

    alvo.acessos = ACESSOS_PADRAO.get(alvo.papel, "recepcao")
    db.session.commit()
    flash(f"Acessos de {alvo.nome} restaurados ao padrão do perfil.", "success")
    return redirect(url_for("painel.acessos"))


def _faixas_permitidas():
    todas = list(FAIXAS)
    if current_user.is_admin or current_user.papel != "pedagogico":
        return todas
    permitidas = set(current_user.lista_faixas())
    if not permitidas:
        return todas
    return [(v, r) for v, r in todas if v in permitidas]


def _visita_acessivel(visita_id: int) -> Visita | None:
    visita = db.session.get(Visita, visita_id)
    if not visita or visita.instituicao_id != current_user.instituicao_id:
        return None
    faixas = current_user.lista_faixas()
    if (
        current_user.papel == "pedagogico"
        and faixas
        and not current_user.is_admin
        and visita.faixa not in faixas
    ):
        return None
    return visita
