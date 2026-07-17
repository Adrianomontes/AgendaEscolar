"""Factory da aplicação Agenda Escolar."""
from __future__ import annotations

import secrets
from datetime import time

from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_login import current_user

from app.extensions import db, login_manager
from config import Config


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    login_manager.init_app(app)

    from app.models import Responsavel, Usuario

    @login_manager.user_loader
    def load_user(user_id: str):
        if not user_id:
            return None
        if user_id.startswith("r:"):
            return db.session.get(Responsavel, int(user_id[2:]))
        if user_id.startswith("u:"):
            return db.session.get(Usuario, int(user_id[2:]))
        # legado numérico → tenta usuario
        try:
            return db.session.get(Usuario, int(user_id))
        except (TypeError, ValueError):
            return None

    @app.context_processor
    def inject_globals():
        def csrf_token():
            token = session.get("csrf_token")
            if not token:
                token = secrets.token_urlsafe(32)
                session["csrf_token"] = token
            return token

        def csrf():
            return f'<input type="hidden" name="csrf_token" value="{csrf_token()}">'

        return {
            "app_nome": app.config.get("APP_NOME", "Agenda Escolar"),
            "csrf": csrf,
            "csrf_token": csrf_token,
        }

    @app.before_request
    def validar_csrf():
        if request.method not in ("POST", "PUT", "DELETE", "PATCH"):
            return None
        if request.endpoint and (
            request.endpoint.startswith("static") or request.endpoint.endswith("_json")
        ):
            return None
        token_form = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if not token_form or token_form != session.get("csrf_token"):
            flash("Sessão expirada. Recarregue a página e tente de novo.", "warning")
            return redirect(request.referrer or url_for("publico.index"))
        return None

    from app.auth.routes import auth_bp
    from app.painel.routes import painel_bp
    from app.publico.routes import publico_bp

    app.register_blueprint(publico_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(painel_bp, url_prefix="/painel")

    with app.app_context():
        db.create_all()
        _seed_demo(app)

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("erro.html", codigo=404, mensagem="Página não encontrada."), 404

    return app


def _seed_demo(app):
    """Cria instituição e usuários demo se o banco estiver vazio."""
    from app.models import AgendaConfig, Instituicao, Usuario

    if Instituicao.query.first():
        return

    inst = Instituicao(
        nome="Escola Demonstração",
        cidade="São Paulo",
        telefone="(11) 3000-0000",
        email="contato@escola-demo.local",
    )
    db.session.add(inst)
    db.session.flush()

    admin = Usuario(
        instituicao_id=inst.id,
        nome="Administrador",
        email="admin@escola.local",
        papel="direcao",
        is_admin=True,
        faixas="infantil,anos_iniciais,anos_finais,medio,outra",
    )
    admin.set_senha("admin123")
    db.session.add(admin)

    ped = Usuario(
        instituicao_id=inst.id,
        nome="Coord. Pedagógica Infantil",
        email="pedagogico@escola.local",
        papel="pedagogico",
        faixas="infantil",
    )
    ped.set_senha("pedago123")
    db.session.add(ped)

    # Seg–sex 9h–11h e 14h–16h, 2 vagas/hora
    for dia in range(5):
        for hi, hf in ((time(9, 0), time(11, 0)), (time(14, 0), time(16, 0))):
            db.session.add(
                AgendaConfig(
                    instituicao_id=inst.id,
                    dia_semana=dia,
                    hora_inicio=hi,
                    hora_fim=hf,
                    vagas_por_horario=2,
                )
            )
    db.session.commit()
    app.logger.info(
        "Seed demo: admin@escola.local / admin123 | pedagogico@escola.local / pedago123"
    )
