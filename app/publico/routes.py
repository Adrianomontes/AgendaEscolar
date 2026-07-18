from datetime import date, datetime

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import FAIXAS, Instituicao, Responsavel, Visita
from app.services.visitas import criar_visita, horarios_disponiveis

publico_bp = Blueprint("publico", __name__)


def _instituicao_padrao() -> Instituicao | None:
    return Instituicao.query.filter_by(ativo=True).first()


@publico_bp.route("/")
def index():
    return render_template(
        "publico/index.html",
        instituicao=_instituicao_padrao(),
        sla=current_app.config.get("SLA_MINUTOS", 30),
    )


@publico_bp.route("/agendar", methods=["GET", "POST"])
@login_required
def agendar():
    if not isinstance(current_user, Responsavel):
        flash("Área exclusiva de pais e responsáveis.", "warning")
        return redirect(url_for("painel.dashboard"))

    inst = _instituicao_padrao()
    if not inst:
        flash("Nenhuma instituição configurada.", "danger")
        return redirect(url_for("publico.index"))

    if request.method == "POST":
        try:
            data_str = request.form.get("data") or ""
            hora_str = request.form.get("hora") or ""
            data_v = datetime.strptime(data_str, "%Y-%m-%d").date()
            hora_v = datetime.strptime(hora_str, "%H:%M").time()
            visita = criar_visita(
                instituicao_id=inst.id,
                responsavel_id=current_user.id,
                data_visita=data_v,
                hora_visita=hora_v,
                faixa=request.form.get("faixa") or "outra",
                nome_aluno=request.form.get("nome_aluno") or "",
                idade_aluno=request.form.get("idade_aluno") or "",
                observacao=request.form.get("observacao") or "",
            )
        except ValueError as exc:
            flash(str(exc), "warning")
            return redirect(url_for("publico.agendar"))
        except Exception:
            flash("Não foi possível agendar. Verifique a data e o horário.", "danger")
            return redirect(url_for("publico.agendar"))

        flash(
            f"Visita {visita.protocolo} solicitada. A escola confirma em até "
            f"{current_app.config.get('SLA_MINUTOS', 30)} minutos (horário comercial), "
            "por esta plataforma.",
            "success",
        )
        return redirect(url_for("publico.minhas_visitas"))

    return render_template(
        "publico/agendar.html",
        instituicao=inst,
        faixas=FAIXAS,
        hoje=date.today().isoformat(),
    )


@publico_bp.route("/horarios.json")
@login_required
def horarios_json():
    inst = _instituicao_padrao()
    if not inst:
        return jsonify({"ok": False, "horarios": []})
    data_str = request.args.get("data") or ""
    try:
        dia = datetime.strptime(data_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"ok": False, "horarios": []})
    return jsonify({"ok": True, "horarios": horarios_disponiveis(inst.id, dia)})


@publico_bp.route("/minhas-visitas")
@login_required
def minhas_visitas():
    if not isinstance(current_user, Responsavel):
        return redirect(url_for("painel.dashboard"))
    lista = (
        Visita.query.filter_by(responsavel_id=current_user.id)
        .order_by(Visita.data.desc(), Visita.hora.desc())
        .all()
    )
    return render_template("publico/minhas_visitas.html", visitas=lista)


@publico_bp.route("/visita/<int:visita_id>/cancelar", methods=["POST"])
@login_required
def cancelar_visita(visita_id: int):
    if not isinstance(current_user, Responsavel):
        flash("Ação não permitida.", "danger")
        return redirect(url_for("publico.index"))
    visita = db.session.get(Visita, visita_id)
    if not visita or visita.responsavel_id != current_user.id:
        flash("Visita não encontrada.", "danger")
        return redirect(url_for("publico.minhas_visitas"))
    if visita.status not in ("pendente", "confirmada"):
        flash("Esta visita não pode ser cancelada.", "warning")
        return redirect(url_for("publico.minhas_visitas"))
    visita.status = "cancelada"
    visita.membro_equipe_id = None
    db.session.commit()
    flash("Visita cancelada. O horário e a equipe foram liberados.", "success")
    return redirect(url_for("publico.minhas_visitas"))
