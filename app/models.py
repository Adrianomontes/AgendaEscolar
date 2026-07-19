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
    ("recepcao", "Recepção"),
    ("financeiro", "Financeiro"),
    ("secretaria", "Secretaria"),
)

# Nível hierárquico (maior = mais autoridade). Baixa de visita confirmada: >= 80 ou admin.
HIERARQUIA_PAPEIS = {
    "direcao": 100,
    "administrativo": 80,
    "pedagogico": 80,
    "secretaria": 40,
    "financeiro": 40,
    "recepcao": 20,
}
NIVEL_GESTOR = 80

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

PERIODOS = (
    ("manha", "Manhã"),
    ("tarde", "Tarde"),
    ("ambos", "Ambos"),
)

SERIES_PRETENDIDAS = (
    ("G1", "G1"),
    ("G2", "G2"),
    ("G3", "G3"),
    ("G4", "G4"),
    ("G5", "G5"),
    ("1ano", "1º Ano"),
    ("2ano", "2º Ano"),
    ("3ano", "3º Ano"),
    ("4ano", "4º Ano"),
    ("5ano", "5º Ano"),
    ("6ano", "6º Ano"),
    ("7ano", "7º Ano"),
    ("8ano", "8º Ano"),
    ("9ano", "9º Ano"),
    ("medio1", "1º Ano Médio"),
    ("medio2", "2º Ano Médio"),
    ("medio3", "3º Ano Médio"),
    ("outra", "Outra"),
)

UNIDADES = (
    ("unidade_1", "Unidade 1"),
    ("unidade_2", "Unidade 2"),
    ("outra", "Outra"),
)

ORIGENS_CONTATO = (
    ("telefone", "Telefone"),
    ("site", "Site / internet"),
    ("indicacao", "Indicação"),
    ("redes", "Redes sociais"),
    ("presencial", "Presencial"),
    ("outro", "Outro"),
)

PRESENTES = (
    ("", "—"),
    ("ok", "Presente (OK)"),
    ("nao", "Não compareceu"),
)

RESULTADOS = (
    ("", "—"),
    ("matriculado", "Matriculado"),
    ("reserva", "Com reserva"),
    ("em_analise", "Em análise"),
    ("desistiu", "Desistiu"),
    ("outro", "Outro"),
)


def faixa_da_serie(serie: str | None) -> str:
    """Mapeia série pretendida → faixa pedagógica (filtro interno)."""
    s = (serie or "").strip()
    if s in ("G1", "G2", "G3", "G4", "G5"):
        return "infantil"
    if s in ("1ano", "2ano", "3ano", "4ano", "5ano"):
        return "anos_iniciais"
    if s in ("6ano", "7ano", "8ano", "9ano"):
        return "anos_finais"
    if s.startswith("medio"):
        return "medio"
    return "outra"


# Telas do painel (controle de acesso pelo admin)
TELAS = (
    ("painel", "Painel / solicitações"),
    ("visitas", "Pesquisa de visitas"),
    ("visita_editar", "Criar e editar visitas"),
    ("equipe", "Equipe (quem recebe)"),
    ("recepcao", "Recepção (calendário)"),
    ("indicadores", "Indicadores e análise"),
    ("gmail", "Configurar Gmail"),
    ("outlook", "Configurar Outlook"),
    ("auditoria", "Log de alterações"),
    ("acessos", "Controle de acessos"),
)

# Acessos padrão por papel (quando o usuário ainda não tem lista customizada)
ACESSOS_PADRAO = {
    "direcao": "painel,visitas,visita_editar,equipe,recepcao,indicadores,gmail,outlook,auditoria,acessos",
    "pedagogico": "painel,visitas,visita_editar,recepcao,indicadores,auditoria",
    "administrativo": "painel,visitas,visita_editar,equipe,recepcao,indicadores,gmail,outlook,auditoria",
    "recepcao": "recepcao,visita_editar,visitas",
    "secretaria": "painel,visitas,visita_editar,recepcao",
    "financeiro": "painel,visitas",
}

# Ordem de preferência da tela inicial após o login
HOME_TELAS = (
    ("painel", "painel.dashboard"),
    ("recepcao", "painel.recepcao"),
    ("visitas", "painel.visitas"),
    ("indicadores", "painel.indicadores"),
    ("equipe", "painel.equipe"),
    ("gmail", "painel.gmail"),
    ("outlook", "painel.outlook"),
    ("auditoria", "painel.auditoria"),
    ("acessos", "painel.acessos"),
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
    # CSV das chaves em TELAS; vazio = usa ACESSOS_PADRAO do papel
    acessos = db.Column(db.String(255), default="")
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

    def lista_acessos(self) -> list[str]:
        if self.is_admin:
            return [k for k, _ in TELAS]
        raw = (self.acessos or "").strip()
        if raw:
            permitidas = {k for k, _ in TELAS}
            return [x.strip() for x in raw.split(",") if x.strip() in permitidas]
        padrao = ACESSOS_PADRAO.get(self.papel) or ACESSOS_PADRAO.get("secretaria", "")
        return [x.strip() for x in padrao.split(",") if x.strip()]

    def tem_acesso(self, tela: str) -> bool:
        if self.is_admin:
            return True
        return tela in self.lista_acessos()

    def nivel_hierarquia(self) -> int:
        if self.is_admin:
            return 100
        return int(HIERARQUIA_PAPEIS.get(self.papel, 0))

    def eh_gestor(self) -> bool:
        """Direção, coordenações ou admin — podem baixar visita confirmada."""
        return self.nivel_hierarquia() >= NIVEL_GESTOR

    def pode_baixar_confirmada(self) -> bool:
        return self.eh_gestor()

    def endpoint_home(self) -> str:
        acessos = set(self.lista_acessos())
        for chave, endpoint in HOME_TELAS:
            if chave in acessos:
                return endpoint
        return "publico.index"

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
    # E-mail Microsoft 365 / Outlook (mesmo da agenda)
    email_outlook = db.Column(db.String(255), default="")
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
        base = f"{self.nome} — {self.cargo_rotulo} · {self.setores_rotulo}"
        if (self.email_outlook or "").strip():
            return f"{base} · Outlook"
        return base

    @property
    def tem_outlook(self) -> bool:
        return "@" in (self.email_outlook or "")

    @property
    def tem_agenda_email(self) -> bool:
        """E-mail usado na agenda externa (Gmail ou Outlook)."""
        return "@" in (self.email_outlook or "")


class GoogleConfig(db.Model):
    """Integração Google Calendar (Gmail)."""

    __tablename__ = "google_config"

    id = db.Column(db.Integer, primary_key=True)
    instituicao_id = db.Column(
        db.Integer, db.ForeignKey("instituicoes.id"), unique=True, nullable=False
    )
    client_id = db.Column(db.String(200), default="")
    # client_secret só no .env (GOOGLE_CLIENT_SECRET)
    redirect_uri = db.Column(db.String(400), default="")
    # Conta Gmail autorizada no teste (ex.: seu e-mail)
    conta_teste = db.Column(db.String(255), default="")
    refresh_token = db.Column(db.Text, default="")
    access_token = db.Column(db.Text, default="")
    token_expiry = db.Column(db.DateTime)
    ativo = db.Column(db.Boolean, default=False)
    sincronizar_ao_confirmar = db.Column(db.Boolean, default=True)
    passos_ok = db.Column(db.String(80), default="")
    ultimo_teste_em = db.Column(db.DateTime)
    ultimo_teste_ok = db.Column(db.Boolean, default=False)
    ultimo_teste_msg = db.Column(db.String(400), default="")
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    instituicao = db.relationship("Instituicao", backref=db.backref("google", uselist=False))

    def lista_passos_ok(self) -> list[str]:
        return [p.strip() for p in (self.passos_ok or "").split(",") if p.strip()]

    def marcar_passo(self, passo: str, ok: bool = True) -> None:
        atuais = set(self.lista_passos_ok())
        if ok:
            atuais.add(str(passo))
        else:
            atuais.discard(str(passo))
        self.passos_ok = ",".join(sorted(atuais, key=lambda x: int(x) if x.isdigit() else 99))


class OutlookConfig(db.Model):
    """Credenciais e estado da integração Microsoft Graph / Outlook."""

    __tablename__ = "outlook_config"

    id = db.Column(db.Integer, primary_key=True)
    instituicao_id = db.Column(
        db.Integer, db.ForeignKey("instituicoes.id"), unique=True, nullable=False
    )
    tenant_id = db.Column(db.String(120), default="")
    client_id = db.Column(db.String(120), default="")
    # Segredo fica só no .env (OUTLOOK_CLIENT_SECRET); aqui só marcamos se já testou
    redirect_uri = db.Column(db.String(400), default="")
    ativo = db.Column(db.Boolean, default=False)
    # Passos concluídos no assistente (csv: 1,2,3…)
    passos_ok = db.Column(db.String(80), default="")
    ultimo_teste_em = db.Column(db.DateTime)
    ultimo_teste_ok = db.Column(db.Boolean, default=False)
    ultimo_teste_msg = db.Column(db.String(400), default="")
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    instituicao = db.relationship("Instituicao", backref=db.backref("outlook", uselist=False))

    def lista_passos_ok(self) -> list[str]:
        return [p.strip() for p in (self.passos_ok or "").split(",") if p.strip()]

    def marcar_passo(self, passo: str, ok: bool = True) -> None:
        atuais = set(self.lista_passos_ok())
        if ok:
            atuais.add(str(passo))
        else:
            atuais.discard(str(passo))
        self.passos_ok = ",".join(sorted(atuais, key=lambda x: int(x) if x.isdigit() else 99))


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


visita_membros = db.Table(
    "visita_membros",
    db.Column("visita_id", db.Integer, db.ForeignKey("visitas.id"), primary_key=True),
    db.Column("membro_id", db.Integer, db.ForeignKey("membros_equipe.id"), primary_key=True),
)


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

    # --- Dados do solicitante (planilha / pré-visita) ---
    nome_aluno = db.Column(db.String(180))  # Criança
    nome_mae = db.Column(db.String(180))
    nome_pai = db.Column(db.String(180))
    telefone_contato = db.Column(db.String(40))
    serie_pretendida = db.Column(db.String(40))
    periodo_pretendido = db.Column(db.String(20))
    ano_pretendido = db.Column(db.String(10))
    unidade = db.Column(db.String(40))
    data_nascimento = db.Column(db.Date)
    idade_aluno = db.Column(db.String(40))
    origem_contato = db.Column(db.String(40))
    observacao = db.Column(db.Text)

    status = db.Column(db.String(20), default="pendente", nullable=False, index=True)
    google_event_id = db.Column(db.String(255), default="")
    # IDs CSV de membros que se ausentaram (ex.: removeram o evento no Gmail)
    membros_ausentes = db.Column(db.String(255), default="")
    gmail_precisa_assumir = db.Column(db.Boolean, default=False)
    # Baixa de confirmada: recepção solicita; gestor autoriza
    cancelamento_solicitado = db.Column(db.Boolean, default=False)
    cancelamento_solicitado_em = db.Column(db.DateTime)
    cancelamento_solicitado_por_id = db.Column(
        db.Integer, db.ForeignKey("usuarios.id"), nullable=True
    )
    cancelamento_motivo = db.Column(db.String(255), default="")

    # Legado: 1º membro (mantido sincronizado com a relação N:N)
    membro_equipe_id = db.Column(db.Integer, db.ForeignKey("membros_equipe.id"), nullable=True, index=True)
    atendido_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True)

    # --- Resultado da visita (pós-atendimento, preenchido na pesquisa) ---
    presente = db.Column(db.String(10), default="")
    data_reserva = db.Column(db.Date)
    posicao = db.Column(db.String(120))
    resultado = db.Column(db.String(40))
    motivo_aceite = db.Column(db.String(255))
    motivo_desistencia = db.Column(db.Text)
    pontos_melhoria = db.Column(db.Text)

    criado_em = db.Column(db.DateTime, default=datetime.utcnow)
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    instituicao = db.relationship("Instituicao")
    responsavel = db.relationship("Responsavel", backref="visitas")
    membro = db.relationship("MembroEquipe", foreign_keys=[membro_equipe_id])
    membros = db.relationship(
        "MembroEquipe",
        secondary=visita_membros,
        backref=db.backref("visitas_atribuidas", lazy="dynamic"),
    )
    atendido_por = db.relationship("Usuario", foreign_keys=[atendido_por_id])
    cancelamento_solicitado_por = db.relationship(
        "Usuario", foreign_keys=[cancelamento_solicitado_por_id]
    )

    def limpar_solicitacao_cancelamento(self) -> None:
        self.cancelamento_solicitado = False
        self.cancelamento_solicitado_em = None
        self.cancelamento_solicitado_por_id = None
        self.cancelamento_motivo = ""

    @property
    def faixa_rotulo(self) -> str:
        return dict(FAIXAS).get(self.faixa, self.faixa)

    @property
    def status_rotulo(self) -> str:
        return dict(STATUS_VISITA).get(self.status, self.status)

    @property
    def serie_rotulo(self) -> str:
        return dict(SERIES_PRETENDIDAS).get(self.serie_pretendida or "", self.serie_pretendida or "—")

    @property
    def periodo_rotulo(self) -> str:
        return dict(PERIODOS).get(self.periodo_pretendido or "", self.periodo_pretendido or "—")

    @property
    def unidade_rotulo(self) -> str:
        return dict(UNIDADES).get(self.unidade or "", self.unidade or "—")

    @property
    def origem_rotulo(self) -> str:
        return dict(ORIGENS_CONTATO).get(self.origem_contato or "", self.origem_contato or "—")

    @property
    def presente_rotulo(self) -> str:
        return dict(PRESENTES).get(self.presente or "", "—")

    @property
    def resultado_rotulo(self) -> str:
        return dict(RESULTADOS).get(self.resultado or "", self.resultado or "—")

    @property
    def membros_lista(self) -> list:
        ms = list(self.membros or [])
        if not ms and self.membro:
            return [self.membro]
        return ms

    @property
    def membros_nomes(self) -> str:
        nomes = [m.nome for m in self.membros_lista]
        return ", ".join(nomes) if nomes else "—"

    def ids_membros_ausentes(self) -> set[int]:
        raw = (self.membros_ausentes or "").strip()
        if not raw:
            return set()
        out: set[int] = set()
        for part in raw.split(","):
            part = part.strip()
            if part.isdigit():
                out.add(int(part))
        return out

    def membro_esta_ausente(self, membro_id: int) -> bool:
        return membro_id in self.ids_membros_ausentes()

    @property
    def membros_exibicao(self) -> list[dict]:
        """Lista {id, nome, ausente} para pintar nomes em vermelho no painel."""
        ausentes = self.ids_membros_ausentes()
        return [
            {"id": m.id, "nome": m.nome, "ausente": m.id in ausentes}
            for m in self.membros_lista
        ]

    @property
    def tem_alerta_gmail(self) -> bool:
        return bool(self.gmail_precisa_assumir) or bool(self.ids_membros_ausentes())

    def limpar_alerta_ausencia_gmail(self) -> None:
        self.membros_ausentes = ""
        self.gmail_precisa_assumir = False

    def registrar_ausencia_gmail(self, ids_ausentes: list[int]) -> None:
        """Marca ausência sem desconfirmar a visita nem remover a equipe."""
        atuais = self.ids_membros_ausentes()
        atuais.update(int(i) for i in ids_ausentes if i)
        ids_equipe = {m.id for m in self.membros_lista}
        atuais &= ids_equipe  # só quem ainda está na visita
        self.membros_ausentes = ",".join(str(i) for i in sorted(atuais))
        ativos = [m for m in self.membros_lista if m.id not in atuais]
        self.gmail_precisa_assumir = len(self.membros_lista) > 0 and len(ativos) == 0

    def definir_membros(self, membros: list) -> None:
        self.membros = list(membros or [])
        self.membro_equipe_id = self.membros[0].id if self.membros else None
        # Remove ausências de quem saiu da equipe; recalcula alerta
        ids_ok = {m.id for m in self.membros}
        ausentes = self.ids_membros_ausentes() & ids_ok
        self.membros_ausentes = ",".join(str(i) for i in sorted(ausentes))
        ativos = [m for m in self.membros if m.id not in ausentes]
        self.gmail_precisa_assumir = bool(self.membros) and len(ativos) == 0

    def limpar_membros(self) -> None:
        self.membros = []
        self.membro_equipe_id = None
        self.limpar_alerta_ausencia_gmail()


class LogRegistro(db.Model):
    """Trilha de auditoria em banco SQLite separado (bind logs)."""

    __tablename__ = "log_registros"
    __bind_key__ = "logs"

    id = db.Column(db.Integer, primary_key=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, index=True, nullable=False)
    instituicao_id = db.Column(db.Integer, index=True)
    usuario_id = db.Column(db.Integer, index=True)
    usuario_nome = db.Column(db.String(180), default="")
    usuario_email = db.Column(db.String(255), default="")
    usuario_papel = db.Column(db.String(40), default="")
    acao = db.Column(db.String(80), nullable=False, index=True)
    entidade = db.Column(db.String(60), default="")
    entidade_id = db.Column(db.Integer)
    protocolo = db.Column(db.String(40), default="")
    resumo = db.Column(db.String(500), default="")
    detalhes = db.Column(db.Text, default="")
    ip = db.Column(db.String(60), default="")

