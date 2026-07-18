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
        _ensure_schema(app)
        _seed_demo(app)

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("erro.html", codigo=404, mensagem="Página não encontrada."), 404

    return app


def _ensure_schema(app):
    """Garante colunas/tabelas novas em SQLite já existente."""
    from sqlalchemy import inspect, text

    insp = inspect(db.engine)
    tabelas = set(insp.get_table_names())

    if "membros_equipe" not in tabelas:
        db.session.execute(
            text(
                "CREATE TABLE membros_equipe ("
                "id INTEGER NOT NULL PRIMARY KEY, "
                "instituicao_id INTEGER NOT NULL, "
                "nome VARCHAR(180) NOT NULL, "
                "cargo VARCHAR(40) NOT NULL DEFAULT 'pedagogico', "
                "setores VARCHAR(200) DEFAULT '', "
                "ativo BOOLEAN NOT NULL DEFAULT 1, "
                "criado_em DATETIME, "
                "FOREIGN KEY(instituicao_id) REFERENCES instituicoes (id)"
                ")"
            )
        )
        db.session.commit()
        app.logger.info("Tabela membros_equipe criada.")

    if "visitas" in tabelas:
        cols = {c["name"] for c in insp.get_columns("visitas")}
        if "membro_equipe_id" not in cols:
            db.session.execute(
                text("ALTER TABLE visitas ADD COLUMN membro_equipe_id INTEGER")
            )
            db.session.commit()
            app.logger.info("Coluna visitas.membro_equipe_id adicionada.")


def _seed_demo(app):
    """Cria instituição, usuários e equipe demo se necessário."""
    from app.models import AgendaConfig, Instituicao, MembroEquipe, Usuario

    inst = Instituicao.query.first()
    if not inst:
        inst = Instituicao(
            nome="Escola Demonstração",
            cidade="São Paulo",
            telefone="(11) 3000-0000",
            email="contato@escola-demo.local",
        )
        db.session.add(inst)
        db.session.flush()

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

    # Garante logins demo (recria senha se o usuário existir)
    for email, nome, papel, senha, faixas, is_admin in (
        (
            "admin@escola.local",
            "Administrador",
            "direcao",
            "admin123",
            "infantil,anos_iniciais,anos_finais,medio,outra",
            True,
        ),
        (
            "pedagogico@escola.local",
            "Coord. Pedagógica Infantil",
            "pedagogico",
            "pedago123",
            "infantil",
            False,
        ),
    ):
        u = Usuario.query.filter_by(email=email).first()
        if not u:
            u = Usuario(
                instituicao_id=inst.id,
                nome=nome,
                email=email,
                papel=papel,
                faixas=faixas,
                is_admin=is_admin,
            )
            db.session.add(u)
        u.set_senha(senha)
        u.ativo = True

    if not MembroEquipe.query.filter_by(instituicao_id=inst.id).first():
        db.session.add_all(
            [
                MembroEquipe(
                    instituicao_id=inst.id,
                    nome="Ana Souza",
                    cargo="pedagogico",
                    setores="infantil",
                ),
                MembroEquipe(
                    instituicao_id=inst.id,
                    nome="Bruno Lima",
                    cargo="pedagogico",
                    setores="anos_iniciais,anos_finais",
                ),
                MembroEquipe(
                    instituicao_id=inst.id,
                    nome="Carla Mendes",
                    cargo="secretaria",
                    setores="",
                ),
                MembroEquipe(
                    instituicao_id=inst.id,
                    nome="Diego Rocha",
                    cargo="direcao",
                    setores="",
                ),
            ]
        )

    db.session.commit()
    app.logger.info(
        "Demo: admin@escola.local / admin123 | pedagogico@escola.local / pedago123"
    )
