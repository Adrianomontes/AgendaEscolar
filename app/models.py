"""Modelos — instituição escolar, usuários, equipe e visitas."""
from __future__ import annotations

from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

# Papéis / cargos internos da escola
PAPEIS = (
    ("direcao", "Direção"),
    ("pedagogico", "Coordenação pedagógica"),
    ("administrativo", "Coordenação administrativa"),
    ("financeiro", "Financeiro"),
    ("secretaria", "Secretaria"),
)

# Faixas etárias / segmentos (setor de atendimento)
FAIXAS = (
    ("infantil", "Educação Infantil"),
    ("anos_iniciais", "Ensino Fundamental — Anos Iniciais"),
    ("anos_finais", "Ensino Fundamental — Anos Finais"),
    ("medio", "Ensino Médio"),
    ("outra", "Outra / a definir"),
)

STATUS_VISITA = (
    ("pendente", "Pendente"),
    ("confirmada", "Confirmada"),
    ("recusada", "Recusada"),
    ("cancelada", "Cancelada"),
    ("realizada", "Realizada"),
)


class Instituicao(db.Model):
    __tablename__ = "instituicoes"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(180), nullable=False)
    cidade = db.Column(db.String(120))
    telefone = db.Column(db.String(40))
    email = db.Column(db.String(255))
    ativo = db.Column(db.Boolean, default=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)


class Usuario(UserMixin, db.Model):
    """Login da equipe (acesso ao painel)."""

    __tablename__ = "usuarios"

    id = db.Column(db.Integer, primary_key=True)
    instituicao_id = db.Column(db.Integer, db.ForeignKey("instituicoes.id"), nullable=False)
    nome = db.Column(db.String(180), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    senha_hash = db.Column(db.String(255), nullable=False)
    papel = db.Column(db.String(40), default="secretaria", nullable=False)
    faixas = db.Column(db.String(200), default="")
    ativo = db.Column(db.Boolean, default=True)
    is_admin = db.Column(db.Boolean, default=False)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

    instituicao = db.relationship("Instituicao", backref="usuarios")

    def set_senha(self, senha: str) -> None:
        self.senha_hash = generate_password_hash(senha)

    def checar_senha(self, senha: str) -> bool:
        return check_password_hash(self.senha_hash, senha)

    @property
    def papel_rotulo(self) -> str:
        return dict(PAPEIS).get(self.papel, self.papel)

    def lista_faixas(self) -> list[str]:
        if not self.faixas:
            return []
        return [f.strip() for f in self.faixas.split(",") if f.strip()]

    def get_id(self) -> str:
        return f"u:{self.id}"


class MembroEquipe(db.Model):
    """Pré-cadastro da equipe que recebe as famílias (nome, cargo, setor)."""

    __tablename__ = "membros_equipe"

    id = db.Column(db.Integer, primary_key=True)
    instituicao_id = db.Column(db.Integer, db.ForeignKey("instituicoes.id"), nullable=False, index=True)
    nome = db.Column(db.String(180), nullable=False)
    cargo = db.Column(db.String(40), nullable=False, default="pedagogico")  # PAPEIS
    # Setores/faixas que atende (csv)
    setores = db.Column(db.String(200), default="")
    ativo = db.Column(db.Boolean, default=True, nullable=False)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

    instituicao = db.relationship("Instituicao", backref="membros")

    @property
    def cargo_rotulo(self) -> str:
        return dict(PAPEIS).get(self.cargo, self.cargo)

    def lista_setores(self) -> list[str]:
        if not self.setores:
            return []
        return [s.strip() for s in self.setores.split(",") if s.strip()]

    @property
    def setores_rotulo(self) -> str:
        mapa = dict(FAIXAS)
        partes = [mapa.get(s, s) for s in self.lista_setores()]
        return ", ".join(partes) if partes else "Todos"

    @property
    def rotulo_dropdown(self) -> str:
        return f"{self.nome} — {self.cargo_rotulo} · {self.setores_rotulo}"


class Responsavel(UserMixin, db.Model):
    """Pai/mãe/responsável que agenda visitas."""

    __tablename__ = "responsaveis"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(180), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    telefone = db.Column(db.String(40))
    senha_hash = db.Column(db.String(255), nullable=False)
    ativo = db.Column(db.Boolean, default=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

    def set_senha(self, senha: str) -> None:
        self.senha_hash = generate_password_hash(senha)

    def checar_senha(self, senha: str) -> bool:
        return check_password_hash(self.senha_hash, senha)

    def get_id(self) -> str:
        return f"r:{self.id}"


class AgendaConfig(db.Model):
    """Janelas de visita por dia da semana (0=seg … 6=dom)."""

    __tablename__ = "agenda_config"

    id = db.Column(db.Integer, primary_key=True)
    instituicao_id = db.Column(db.Integer, db.ForeignKey("instituicoes.id"), nullable=False)
    dia_semana = db.Column(db.Integer, nullable=False)
    hora_inicio = db.Column(db.Time, nullable=False)
    hora_fim = db.Column(db.Time, nullable=False)
    vagas_por_horario = db.Column(db.Integer, default=1)
    ativo = db.Column(db.Boolean, default=True)


class Visita(db.Model):
    """Solicitação / agendamento de visita de responsáveis à escola."""

    __tablename__ = "visitas"

    id = db.Column(db.Integer, primary_key=True)
    instituicao_id = db.Column(db.Integer, db.ForeignKey("instituicoes.id"), nullable=False, index=True)
    responsavel_id = db.Column(db.Integer, db.ForeignKey("responsaveis.id"), nullable=False, index=True)
    protocolo = db.Column(db.String(24), unique=True, nullable=False, index=True)

    data = db.Column(db.Date, nullable=False, index=True)
    hora = db.Column(db.Time, nullable=False)
    faixa = db.Column(db.String(40), nullable=False, default="outra")
    nome_aluno = db.Column(db.String(180))
    idade_aluno = db.Column(db.String(40))
    observacao = db.Column(db.Text)
    status = db.Column(db.String(20), default="pendente", nullable=False, index=True)

    # Quem da equipe vai receber a família (pré-cadastro)
    membro_equipe_id = db.Column(db.Integer, db.ForeignKey("membros_equipe.id"), nullable=True, index=True)
    # Quem clicou confirmar/recusar no sistema
    atendido_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True)

    criado_em = db.Column(db.DateTime, default=datetime.utcnow)
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    instituicao = db.relationship("Instituicao")
    responsavel = db.relationship("Responsavel", backref="visitas")
    membro = db.relationship("MembroEquipe", backref="visitas")
    atendido_por = db.relationship("Usuario", foreign_keys=[atendido_por_id])

    @property
    def faixa_rotulo(self) -> str:
        return dict(FAIXAS).get(self.faixa, self.faixa)

    @property
    def status_rotulo(self) -> str:
        return dict(STATUS_VISITA).get(self.status, self.status)
