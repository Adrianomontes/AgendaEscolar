from functools import wraps

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from app.extensions import db
from app.models import FAIXAS, STATUS_VISITA, Usuario, Visita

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
    proximas = db.session.scalars(
        select(Visita)
        .where(
            Visita.instituicao_id == current_user.instituicao_id,
            Visita.status == "confirmada",
        )
        .order_by(Visita.data, Visita.hora)
        .limit(10)
    ).all()
    return render_template(
        "painel/dashboard.html",
        pendentes=pendentes,
        proximas=proximas,
        faixas=FAIXAS,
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
    return render_template(
        "painel/visitas.html",
        visitas=lista,
        filtro_status=status,
        status_opcoes=STATUS_VISITA,
    )


@painel_bp.route("/visitas/<int:visita_id>/confirmar", methods=["POST"])
@escola_requerida
def confirmar(visita_id: int):
    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))
    visita.status = "confirmada"
    visita.atendido_por_id = current_user.id
    db.session.commit()
    flash(f"Visita {visita.protocolo} confirmada.", "success")
    return redirect(url_for("painel.visitas", status="confirmada"))


@painel_bp.route("/visitas/<int:visita_id>/recusar", methods=["POST"])
@escola_requerida
def recusar(visita_id: int):
    visita = _visita_acessivel(visita_id)
    if not visita:
        flash("Visita não encontrada ou fora da sua área.", "danger")
        return redirect(url_for("painel.visitas"))
    visita.status = "recusada"
    visita.atendido_por_id = current_user.id
    db.session.commit()
    flash(f"Visita {visita.protocolo} recusada. O horário foi liberado.", "info")
    return redirect(url_for("painel.visitas"))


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
