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

    @app.route("/sw.js")
    def service_worker():
        from flask import make_response, send_from_directory

        resp = make_response(
            send_from_directory(
                app.static_folder, "sw.js", mimetype="application/javascript"
            )
        )
        resp.headers["Cache-Control"] = "no-cache, max-age=0"
        resp.headers["Service-Worker-Allowed"] = "/"
        return resp

    @app.route("/manifest.webmanifest")
    def web_manifest():
        from flask import send_from_directory

        return send_from_directory(
            app.static_folder,
            "manifest.webmanifest",
            mimetype="application/manifest+json",
        )

    with app.app_context():
        # Carrega modelos (inclui LogRegistro no bind "logs") sem sombrear `app`
        import importlib

        importlib.import_module("app.models")
        db.create_all()
        db.create_all(bind_key="logs")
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
        novas = {
            "membro_equipe_id": "INTEGER",
            "nome_mae": "VARCHAR(180)",
            "nome_pai": "VARCHAR(180)",
            "telefone_contato": "VARCHAR(40)",
            "serie_pretendida": "VARCHAR(40)",
            "periodo_pretendido": "VARCHAR(20)",
            "ano_pretendido": "VARCHAR(10)",
            "unidade": "VARCHAR(40)",
            "data_nascimento": "DATE",
            "origem_contato": "VARCHAR(40)",
            "presente": "VARCHAR(10) DEFAULT ''",
            "data_reserva": "DATE",
            "posicao": "VARCHAR(120)",
            "resultado": "VARCHAR(40)",
            "motivo_desistencia": "TEXT",
            "motivo_aceite": "VARCHAR(255)",
            "pontos_melhoria": "TEXT",
            "google_event_id": "VARCHAR(255) DEFAULT ''",
            "membros_ausentes": "VARCHAR(255) DEFAULT ''",
            "gmail_precisa_assumir": "BOOLEAN DEFAULT 0",
            "cancelamento_solicitado": "BOOLEAN DEFAULT 0",
            "cancelamento_solicitado_em": "DATETIME",
            "cancelamento_solicitado_por_id": "INTEGER",
            "cancelamento_motivo": "VARCHAR(255) DEFAULT ''",
        }
        for col, tipo in novas.items():
            if col not in cols:
                db.session.execute(text(f"ALTER TABLE visitas ADD COLUMN {col} {tipo}"))
                db.session.commit()
                app.logger.info("Coluna visitas.%s adicionada.", col)

    if "visita_membros" not in tabelas:
        db.session.execute(
            text(
                "CREATE TABLE visita_membros ("
                "visita_id INTEGER NOT NULL, "
                "membro_id INTEGER NOT NULL, "
                "PRIMARY KEY (visita_id, membro_id), "
                "FOREIGN KEY(visita_id) REFERENCES visitas (id), "
                "FOREIGN KEY(membro_id) REFERENCES membros_equipe (id)"
                ")"
            )
        )
        db.session.commit()
        app.logger.info("Tabela visita_membros criada.")
        # Migra FK legado → N:N
        try:
            rows = db.session.execute(
                text(
                    "SELECT id, membro_equipe_id FROM visitas "
                    "WHERE membro_equipe_id IS NOT NULL"
                )
            ).all()
            for visita_id, membro_id in rows:
                db.session.execute(
                    text(
                        "INSERT OR IGNORE INTO visita_membros (visita_id, membro_id) "
                        "VALUES (:v, :m)"
                    ),
                    {"v": visita_id, "m": membro_id},
                )
            db.session.commit()
        except Exception:
            db.session.rollback()

    if "usuarios" in tabelas:
        cols = {c["name"] for c in insp.get_columns("usuarios")}
        if "acessos" not in cols:
            db.session.execute(
                text("ALTER TABLE usuarios ADD COLUMN acessos VARCHAR(255) DEFAULT ''")
            )
            db.session.commit()
            app.logger.info("Coluna usuarios.acessos adicionada.")

    if "membros_equipe" in tabelas:
        cols = {c["name"] for c in insp.get_columns("membros_equipe")}
        if "email_outlook" not in cols:
            db.session.execute(
                text(
                    "ALTER TABLE membros_equipe ADD COLUMN email_outlook VARCHAR(255) DEFAULT ''"
                )
            )
            db.session.commit()
            app.logger.info("Coluna membros_equipe.email_outlook adicionada.")

    if "outlook_config" not in tabelas:
        db.session.execute(
            text(
                "CREATE TABLE outlook_config ("
                "id INTEGER NOT NULL PRIMARY KEY, "
                "instituicao_id INTEGER NOT NULL UNIQUE, "
                "tenant_id VARCHAR(120) DEFAULT '', "
                "client_id VARCHAR(120) DEFAULT '', "
                "redirect_uri VARCHAR(400) DEFAULT '', "
                "ativo BOOLEAN DEFAULT 0, "
                "passos_ok VARCHAR(80) DEFAULT '', "
                "ultimo_teste_em DATETIME, "
                "ultimo_teste_ok BOOLEAN DEFAULT 0, "
                "ultimo_teste_msg VARCHAR(400) DEFAULT '', "
                "atualizado_em DATETIME, "
                "FOREIGN KEY(instituicao_id) REFERENCES instituicoes (id)"
                ")"
            )
        )
        db.session.commit()
        app.logger.info("Tabela outlook_config criada.")

    if "google_config" not in tabelas:
        db.session.execute(
            text(
                "CREATE TABLE google_config ("
                "id INTEGER NOT NULL PRIMARY KEY, "
                "instituicao_id INTEGER NOT NULL UNIQUE, "
                "client_id VARCHAR(200) DEFAULT '', "
                "redirect_uri VARCHAR(400) DEFAULT '', "
                "conta_teste VARCHAR(255) DEFAULT '', "
                "refresh_token TEXT DEFAULT '', "
                "access_token TEXT DEFAULT '', "
                "token_expiry DATETIME, "
                "ativo BOOLEAN DEFAULT 0, "
                "sincronizar_ao_confirmar BOOLEAN DEFAULT 1, "
                "passos_ok VARCHAR(80) DEFAULT '', "
                "ultimo_teste_em DATETIME, "
                "ultimo_teste_ok BOOLEAN DEFAULT 0, "
                "ultimo_teste_msg VARCHAR(400) DEFAULT '', "
                "atualizado_em DATETIME, "
                "FOREIGN KEY(instituicao_id) REFERENCES instituicoes (id)"
                ")"
            )
        )
        db.session.commit()
        app.logger.info("Tabela google_config criada.")


def _seed_demo(app):
    """Cria instituição, usuários e equipe demo se necessário."""
    flask_app = app  # evita sombra de `import app...` no namespace local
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
    from app.models import ACESSOS_PADRAO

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
        (
            "coordenacao@escola.local",
            "Coordenação Administrativa",
            "administrativo",
            "coord123",
            "infantil,anos_iniciais,anos_finais,medio,outra",
            False,
        ),
        (
            "recepcao@escola.local",
            "Recepção",
            "recepcao",
            "recep123",
            "",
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
                acessos=ACESSOS_PADRAO.get(papel, ""),
            )
            db.session.add(u)
        else:
            u.nome = nome
            u.papel = papel
            u.faixas = faixas
            u.is_admin = is_admin
            # Atualiza padrão demo (inclui indicadores) nos logins de teste
            u.acessos = ACESSOS_PADRAO.get(papel, "")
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
                MembroEquipe(
                    instituicao_id=inst.id,
                    nome="Elena Prado",
                    cargo="administrativo",
                    setores="",
                ),
            ]
        )

    db.session.commit()

    # Abastece com a planilha real da escola (Excel)
    try:
        from app.services.importar_planilha import importar_planilha_demo

        resultado = importar_planilha_demo(flask_app)
        flask_app.logger.info("Import planilha: %s", resultado)
    except Exception as exc:
        flask_app.logger.warning("Falha ao importar planilha demo: %s", exc)

    flask_app.logger.info(
        "Demo: admin@escola.local/admin123 | pedagogico@escola.local/pedago123 | "
        "coordenacao@escola.local/coord123 | recepcao@escola.local/recep123"
    )
