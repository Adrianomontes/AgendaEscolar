from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.models import Responsavel, Usuario

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Login unificado: tenta colaborador da escola; senão responsável."""
    if current_user.is_authenticated:
        return _redirect_home()

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        senha = request.form.get("senha") or ""
        tipo = request.form.get("tipo") or "auto"

        user = None
        if tipo in ("escola", "auto"):
            user = db.session.query(Usuario).filter_by(email=email, ativo=True).first()
            if user and user.checar_senha(senha):
                login_user(user)
                flash(f"Olá, {user.nome}!", "success")
                return redirect(url_for("painel.dashboard"))
            if tipo == "escola":
                flash("E-mail ou senha inválidos.", "danger")
                return render_template("auth/login.html")

        if tipo in ("responsavel", "auto"):
            user = db.session.query(Responsavel).filter_by(email=email, ativo=True).first()
            if user and user.checar_senha(senha):
                login_user(user)
                flash(f"Olá, {user.nome}!", "success")
                return redirect(url_for("publico.minhas_visitas"))
            flash("E-mail ou senha inválidos.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/cadastro", methods=["GET", "POST"])
def cadastro_responsavel():
    if current_user.is_authenticated:
        return _redirect_home()

    if request.method == "POST":
        nome = (request.form.get("nome") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        telefone = (request.form.get("telefone") or "").strip()
        senha = request.form.get("senha") or ""
        if len(nome) < 2 or "@" not in email or len(senha) < 6:
            flash("Preencha nome, e-mail válido e senha (mín. 6 caracteres).", "warning")
            return render_template("auth/cadastro.html")
        if db.session.query(Responsavel).filter_by(email=email).first():
            flash("Já existe cadastro com este e-mail. Faça login.", "warning")
            return redirect(url_for("auth.login"))
        resp = Responsavel(nome=nome, email=email, telefone=telefone)
        resp.set_senha(senha)
        db.session.add(resp)
        db.session.commit()
        login_user(resp)
        flash("Cadastro criado. Agora você pode solicitar uma visita.", "success")
        return redirect(url_for("publico.agendar"))

    return render_template("auth/cadastro.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Você saiu.", "info")
    return redirect(url_for("publico.index"))


def _redirect_home():
    if isinstance(current_user, Usuario):
        return redirect(url_for("painel.dashboard"))
    return redirect(url_for("publico.minhas_visitas"))
