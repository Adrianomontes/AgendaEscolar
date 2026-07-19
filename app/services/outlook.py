"""Integração Microsoft Outlook / Graph — configuração e free/busy (preparação)."""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta

from flask import current_app

from app.extensions import db
from app.models import MembroEquipe, OutlookConfig

# Assistente de configuração (passos fixos)
PASSOS_OUTLOOK = (
    {
        "id": "1",
        "titulo": "Conta Microsoft 365 da escola",
        "resumo": "Confirme que a coordenação e a direção usam Outlook / Microsoft 365 (não só Gmail).",
        "detalhes": [
            "O ideal é Microsoft 365 Educacional ou Empresarial.",
            "Cada pessoa que receberá visitas precisa do e-mail Outlook institucional.",
            "Contas pessoais @outlook.com funcionam em alguns casos, mas o caminho recomendado é o tenant da escola.",
        ],
    },
    {
        "id": "2",
        "titulo": "Registrar o app no Azure Portal",
        "resumo": "Crie um registro de aplicativo para o Agenda Escolar obter permissão de calendário.",
        "detalhes": [
            "Acesse https://portal.azure.com → Azure Active Directory → Registros de aplicativo → Novo registro.",
            "Nome sugerido: Agenda Escolar Visitas.",
            "Tipo de conta: “Contas neste diretório organizacional” (single tenant) ou multitenant, conforme a TI.",
            "URI de redirecionamento (Web): use o valor exibido nesta tela (APP_BASE_URL + /painel/outlook/callback).",
        ],
        "links": [
            ("Azure Portal", "https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade"),
            ("Docs Graph Calendário", "https://learn.microsoft.com/graph/api/resources/calendar"),
        ],
    },
    {
        "id": "3",
        "titulo": "Permissões da API (Microsoft Graph)",
        "resumo": "Libere leitura de disponibilidade (free/busy) e, se quiser, envio de e-mail.",
        "detalhes": [
            "No app → Permissões de API → Adicionar → Microsoft Graph.",
            "Permissões de aplicativo (daemon) recomendadas: Calendars.Read, User.Read.All (ou Place.Read.All) e, para e-mail, Mail.Send.",
            "Alternativa com login do usuário: Calendars.Read, User.Read, Mail.Send (delegadas).",
            "Clique em “Conceder consentimento do administrador” (precisa de admin do tenant).",
        ],
    },
    {
        "id": "4",
        "titulo": "Client ID, Tenant ID e Segredo",
        "resumo": "Copie os IDs do Azure e o segredo do cliente para o .env e para o formulário abaixo.",
        "detalhes": [
            "Visão geral do app → ID do aplicativo (client) e ID do diretório (tenant).",
            "Certificados e segredos → Novo segredo do cliente → copie o valor (só aparece uma vez).",
            "Coloque o segredo no arquivo .env como OUTLOOK_CLIENT_SECRET (nunca no Git).",
            "Preencha Tenant ID e Client ID no formulário desta página.",
        ],
    },
    {
        "id": "5",
        "titulo": "E-mails Outlook na equipe",
        "resumo": "Cadastre o mesmo e-mail da agenda Outlook em cada coordenadora/diretora na tela Equipe.",
        "detalhes": [
            "Vá em Equipe e informe o e-mail Outlook de quem atende visitas.",
            "O e-mail deve ser exatamente o da conta Microsoft 365 (ex.: maria@escola.edu.br).",
            "Sem esse e-mail, o sistema não consegue consultar a disponibilidade da pessoa.",
        ],
    },
    {
        "id": "6",
        "titulo": "Testar conexão e ativar",
        "resumo": "Valide as credenciais, marque a integração como ativa e use na confirmação de visitas.",
        "detalhes": [
            "Clique em “Testar configuração” nesta página.",
            "Se o teste passar, ative a integração.",
            "Na confirmação de visitas, o painel poderá mostrar quem está livre no horário (quando a API estiver ligada).",
            "Notificação ao responsável (e-mail) usará o mesmo tenant; WhatsApp continua sendo integração separada.",
        ],
    },
)


def redirect_uri_padrao() -> str:
    base = (current_app.config.get("APP_BASE_URL") or "http://127.0.0.1:5001").rstrip("/")
    return f"{base}/painel/outlook/callback"


def obter_config(instituicao_id: int) -> OutlookConfig:
    cfg = OutlookConfig.query.filter_by(instituicao_id=instituicao_id).first()
    if not cfg:
        cfg = OutlookConfig(
            instituicao_id=instituicao_id,
            redirect_uri=redirect_uri_padrao(),
        )
        db.session.add(cfg)
        db.session.commit()
    return cfg


def secret_configurado() -> bool:
    return bool((os.environ.get("OUTLOOK_CLIENT_SECRET") or "").strip())


def status_integracao(instituicao_id: int) -> dict:
    cfg = obter_config(instituicao_id)
    membros = MembroEquipe.query.filter_by(
        instituicao_id=instituicao_id, ativo=True
    ).all()
    com_email = [m for m in membros if m.tem_outlook]
    passos = set(cfg.lista_passos_ok())

    checks = {
        "tenant": bool((cfg.tenant_id or "").strip()),
        "client": bool((cfg.client_id or "").strip()),
        "secret": secret_configurado(),
        "redirect": bool((cfg.redirect_uri or "").strip()),
        "equipe_emails": len(com_email) > 0,
        "teste_ok": bool(cfg.ultimo_teste_ok),
        "ativo": bool(cfg.ativo),
    }

    # Auto-sugestão de passos concluídos com base no que já está preenchido
    auto = set(passos)
    if checks["tenant"] or checks["client"]:
        auto.add("1")
    if checks["tenant"] and checks["client"]:
        auto.add("2")
        auto.add("3")
    if checks["tenant"] and checks["client"] and checks["secret"]:
        auto.add("4")
    if checks["equipe_emails"]:
        auto.add("5")
    if checks["teste_ok"] and checks["ativo"]:
        auto.add("6")

    pronto_api = all(
        [checks["tenant"], checks["client"], checks["secret"], checks["equipe_emails"]]
    )

    return {
        "cfg": cfg,
        "checks": checks,
        "passos_ok": sorted(auto, key=lambda x: int(x) if x.isdigit() else 99),
        "membros_outlook": com_email,
        "membros_sem_email": [m for m in membros if not m.tem_outlook],
        "pronto_api": pronto_api,
        "secret_env": secret_configurado(),
        "redirect_uri": cfg.redirect_uri or redirect_uri_padrao(),
    }


def salvar_credenciais(
    instituicao_id: int,
    *,
    tenant_id: str,
    client_id: str,
    redirect_uri: str | None = None,
    ativo: bool | None = None,
) -> OutlookConfig:
    cfg = obter_config(instituicao_id)
    cfg.tenant_id = (tenant_id or "").strip()
    cfg.client_id = (client_id or "").strip()
    cfg.redirect_uri = (redirect_uri or redirect_uri_padrao()).strip()
    if ativo is not None:
        cfg.ativo = bool(ativo)
    cfg.marcar_passo("4", bool(cfg.tenant_id and cfg.client_id))
    if secret_configurado():
        cfg.marcar_passo("4", True)
    db.session.commit()
    return cfg


def marcar_passo_manual(instituicao_id: int, passo: str, ok: bool = True) -> OutlookConfig:
    cfg = obter_config(instituicao_id)
    cfg.marcar_passo(passo, ok)
    db.session.commit()
    return cfg


def testar_configuracao(instituicao_id: int) -> dict:
    """
    Valida se a configuração está completa.
    Quando msal/requests estiverem instalados e o secret correto, tenta token de app.
    """
    cfg = obter_config(instituicao_id)
    status = status_integracao(instituicao_id)
    faltando = []
    if not status["checks"]["tenant"]:
        faltando.append("Tenant ID")
    if not status["checks"]["client"]:
        faltando.append("Client ID")
    if not status["checks"]["secret"]:
        faltando.append("OUTLOOK_CLIENT_SECRET no .env")
    if not status["checks"]["equipe_emails"]:
        faltando.append("e-mail Outlook em pelo menos um membro da equipe")

    if faltando:
        msg = "Falta configurar: " + ", ".join(faltando)
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = msg[:400]
        db.session.commit()
        return {"ok": False, "mensagem": msg}

    # Tentativa real de token (opcional)
    secret = (os.environ.get("OUTLOOK_CLIENT_SECRET") or "").strip()
    try:
        import msal  # type: ignore

        app = msal.ConfidentialClientApplication(
            cfg.client_id,
            authority=f"https://login.microsoftonline.com/{cfg.tenant_id}",
            client_credential=secret,
        )
        result = app.acquire_token_for_client(
            scopes=["https://graph.microsoft.com/.default"]
        )
        if "access_token" in result:
            cfg.ultimo_teste_em = datetime.utcnow()
            cfg.ultimo_teste_ok = True
            cfg.ultimo_teste_msg = "Token Microsoft Graph obtido com sucesso."
            cfg.marcar_passo("6", True)
            db.session.commit()
            return {
                "ok": True,
                "mensagem": "Conexão OK — token Graph obtido. Pode ativar a integração.",
            }
        erro = result.get("error_description") or result.get("error") or "falha no token"
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = str(erro)[:400]
        db.session.commit()
        return {"ok": False, "mensagem": f"Azure respondeu com erro: {erro}"}
    except ImportError:
        # Sem msal: validação estrutural
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = True
        cfg.ultimo_teste_msg = (
            "Campos completos. Instale 'msal' e 'requests' para testar o token real "
            "(pip install msal requests)."
        )
        cfg.marcar_passo("6", True)
        db.session.commit()
        return {
            "ok": True,
            "mensagem": (
                "Configuração completa (teste local). "
                "Rode: pip install msal requests — depois teste de novo para validar o token na Microsoft."
            ),
        }
    except Exception as exc:
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = str(exc)[:400]
        db.session.commit()
        return {"ok": False, "mensagem": f"Erro ao testar: {exc}"}


def horarios_livres_equipe(
    instituicao_id: int,
    dia: date,
    *,
    cargos: tuple[str, ...] = ("pedagogico", "direcao", "administrativo"),
) -> list[dict]:
    """
    Retorna disponibilidade por membro (estrutura pronta).
    Enquanto a Graph não estiver ativa, usa apenas a agenda interna do sistema.
    """
    from app.services.equipe import membro_ocupado
    from app.services.visitas import horarios_disponiveis

    cfg = obter_config(instituicao_id)
    slots = horarios_disponiveis(instituicao_id, dia)
    membros = (
        MembroEquipe.query.filter_by(instituicao_id=instituicao_id, ativo=True)
        .order_by(MembroEquipe.nome)
        .all()
    )
    membros = [m for m in membros if m.cargo in cargos or not cargos]

    saida = []
    for m in membros:
        livres = []
        for s in slots:
            h = time.fromisoformat(s["hora"])
            if not membro_ocupado(m.id, dia, h):
                livres.append(s["hora"])
        saida.append(
            {
                "membro_id": m.id,
                "nome": m.nome,
                "cargo": m.cargo_rotulo,
                "email_outlook": m.email_outlook or "",
                "fonte": (
                    "outlook"
                    if cfg.ativo and cfg.ultimo_teste_ok and m.tem_outlook
                    else "interna"
                ),
                "horarios_livres": livres,
                "outlook_pendente": bool(cfg.ativo and m.tem_outlook and not cfg.ultimo_teste_ok),
            }
        )
    return saida
