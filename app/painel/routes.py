from functools import wraps

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from app.extensions import db
from app.models import FAIXAS, PAPEIS, STATUS_VISITA, MembroEquipe, Usuario, Visita
from app.services.equipe import membro_ocupado, membros_disponiveis

painel_bp = Blueprint("painel", __name__)


def escola_requerida(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not isinstance(current_user, Usuario):
            flash("Área exclusiva da equipe escolar.", "warning")
            return redirect(url_for("publico.index"))
        return view(*args, **kwargs)

    return wrapper


@painel_bp.route("/")
@escola_requerida
def dashboard():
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
    return render_template(
        "painel/dashboard.html",
        pendentes=pendentes,
        proximas=proximas,
        opcoes_membros=opcoes,
    )


@painel_bp.route("/visitas")
@escola_requerida
def visitas():
    status = (request.args.get("status") or "").strip()
    q = select(Visita).where(Visita.instituicao_id == current_user.instituicao_id)
    faixas = current_user.lista_faixas()
    if current_user.papel == "pedagogico" and faixas and not current_user.is_admin:
        q = q.where(Visita.faixa.in_(faixas))
    if status:
        q = q.where(Visita.status == status)
    lista = db.session.scalars(q.order_by(Visita.data.desc(), Visita.hora.desc()).limit(200)).all()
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
        status_opcoes=STATUS_VISITA,
        opcoes_membros=opcoes,
    )


@painel_bp.route("/visitas/<int:visita_id>/confirmar", methods=["POST"])
@escola_requerida
def confirmar(visita_id: int):
    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))
    if visita.status not in ("pendente",):
        flash("Só é possível confirmar visitas pendentes.", "warning")
        return redirect(url_for("painel.visitas"))

    membro_id = request.form.get("membro_equipe_id", type=int)
    if not membro_id:
        flash("Escolha quem da equipe vai receber a família.", "warning")
        return redirect(request.referrer or url_for("painel.dashboard"))

    membro = db.session.get(MembroEquipe, membro_id)
    if (
        not membro
        or membro.instituicao_id != current_user.instituicao_id
        or not membro.ativo
    ):
        flash("Membro da equipe inválido.", "danger")
        return redirect(request.referrer or url_for("painel.dashboard"))

    setores = membro.lista_setores()
    if setores and visita.faixa not in setores:
        flash(
            f"{membro.nome} não atende o setor «{visita.faixa_rotulo}». Escolha outro.",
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

    visita.status = "confirmada"
    visita.membro_equipe_id = membro.id
    visita.atendido_por_id = current_user.id
    db.session.commit()
    flash(
        f"Visita {visita.protocolo} confirmada. Quem recebe: {membro.nome} ({membro.cargo_rotulo}).",
        "success",
    )
    return redirect(url_for("painel.visitas", status="confirmada"))


@painel_bp.route("/visitas/<int:visita_id>/recusar", methods=["POST"])
@escola_requerida
def recusar(visita_id: int):
    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))
    visita.status = "recusada"
    visita.membro_equipe_id = None
    visita.atendido_por_id = current_user.id
    db.session.commit()
    flash(f"Visita {visita.protocolo} recusada. O horário foi liberado.", "info")
    return redirect(url_for("painel.visitas"))


@painel_bp.route("/visitas/<int:visita_id>/cancelar", methods=["POST"])
@escola_requerida
def cancelar(visita_id: int):
    """Cancela visita pendente ou já confirmada (libera o membro e o horário)."""
    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))
    if visita.status not in ("pendente", "confirmada"):
        flash("Esta visita não pode ser cancelada.", "warning")
        return redirect(url_for("painel.visitas"))
    visita.status = "cancelada"
    visita.membro_equipe_id = None
    visita.atendido_por_id = current_user.id
    db.session.commit()
    flash(f"Visita {visita.protocolo} cancelada. Horário e equipe liberados.", "success")
    return redirect(url_for("painel.visitas"))


@painel_bp.route("/equipe")
@escola_requerida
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
@escola_requerida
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
        ativo=True,
    )
    db.session.add(m)
    db.session.commit()
    flash(f"{m.nome} cadastrado(a) na equipe.", "success")
    return redirect(url_for("painel.equipe"))


@painel_bp.route("/equipe/<int:membro_id>/toggle", methods=["POST"])
@escola_requerida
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
