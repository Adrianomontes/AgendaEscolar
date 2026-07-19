"""Integração Google Calendar (Gmail) — configuração OAuth e sync de eventos."""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlencode

from flask import current_app

from app.extensions import db
from app.models import GoogleConfig, MembroEquipe, Visita

try:
    from zoneinfo import ZoneInfo

    TZ_SP = ZoneInfo("America/Sao_Paulo")
except Exception:
    TZ_SP = timezone(timedelta(hours=-3))

SCOPES = (
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
    "openid",
    "email",
    "profile",
)

PASSOS_GMAIL = (
    {
        "id": "1",
        "titulo": "Projeto no Google Cloud",
        "resumo": "Crie um projeto gratuito no Google Cloud para liberar a API da Agenda.",
        "detalhes": [
            "Acesse https://console.cloud.google.com/ com o Gmail que será usado no teste.",
            "Crie um projeto (ex.: Agenda Escolar Visitas).",
            "Selecione o projeto no topo da página.",
        ],
        "links": [
            ("Google Cloud Console", "https://console.cloud.google.com/"),
        ],
    },
    {
        "id": "2",
        "titulo": "Ativar Google Calendar API",
        "resumo": "Ligue a API de Calendário no projeto.",
        "detalhes": [
            "No menu: APIs e serviços → Biblioteca.",
            "Busque “Google Calendar API” → Ativar.",
        ],
        "links": [
            ("Biblioteca de APIs", "https://console.cloud.google.com/apis/library"),
        ],
    },
    {
        "id": "3",
        "titulo": "Tela de consentimento OAuth",
        "resumo": "Configure o consentimento e adicione seu Gmail como usuário de teste.",
        "detalhes": [
            "APIs e serviços → Tela de consentimento OAuth.",
            "Tipo de usuário: Externo (para testar com Gmail pessoal).",
            "Preencha nome do app, e-mail de suporte e do desenvolvedor.",
            "Em “Usuários de teste”, adicione o seu Gmail (obrigatório enquanto o app está em teste).",
            "Escopos: adicione calendar.events e calendar.readonly (ou deixe para o login pedir).",
        ],
        "links": [
            ("Tela de consentimento", "https://console.cloud.google.com/apis/credentials/consent"),
        ],
    },
    {
        "id": "4",
        "titulo": "Criar credenciais OAuth (Cliente Web)",
        "resumo": "Gere Client ID e Client Secret e cadastre a URI de redirecionamento.",
        "detalhes": [
            "APIs e serviços → Credenciais → Criar credenciais → ID do cliente OAuth.",
            "Tipo: Aplicativo da Web.",
            "URI de redirecionamento autorizada: use exatamente a URL mostrada nesta tela.",
            "Copie o Client ID e o Client Secret.",
            "Client ID → formulário abaixo. Client Secret → arquivo .env (GOOGLE_CLIENT_SECRET).",
        ],
        "links": [
            ("Credenciais", "https://console.cloud.google.com/apis/credentials"),
        ],
    },
    {
        "id": "5",
        "titulo": "Autorizar seu Gmail",
        "resumo": "Clique em “Conectar Gmail” e aceite o acesso à agenda (teste).",
        "detalhes": [
            "Use o mesmo Gmail que você colocou em “Usuários de teste”.",
            "Aceite as permissões de ver e editar eventos do Calendar.",
            "Se aparecer aviso “app não verificado”, escolha Avançado → Ir para Agenda Escolar.",
            "Depois do retorno, o sistema guarda o refresh token para criar eventos.",
        ],
    },
    {
        "id": "6",
        "titulo": "Ativar sincronização",
        "resumo": "Só sobe no Gmail quando a visita for confirmada.",
        "detalhes": [
            "Marque “Ativar integração” e “Criar evento no Calendar ao confirmar visita”.",
            "Fluxo 1 — responsável agenda: fica pendente até a escola confirmar.",
            "Fluxo 2 — escola agenda: também nasce pendente; recepção contata a equipe e confirma.",
            "Ao confirmar, o evento sobe no Gmail da conta conectada (e convida e-mails da equipe).",
            "Em Reservas Gmail você vê os dias já ocupados.",
            "Para ver a agenda de outros e-mails, compartilhe free/busy com a conta conectada.",
        ],
    },
)


def redirect_uri_padrao() -> str:
    base = (current_app.config.get("APP_BASE_URL") or "http://127.0.0.1:5001").rstrip("/")
    return f"{base}/painel/gmail/callback"


def secret_configurado() -> bool:
    return bool((os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip())


def obter_config(instituicao_id: int) -> GoogleConfig:
    cfg = GoogleConfig.query.filter_by(instituicao_id=instituicao_id).first()
    if not cfg:
        cfg = GoogleConfig(
            instituicao_id=instituicao_id,
            redirect_uri=redirect_uri_padrao(),
        )
        db.session.add(cfg)
        db.session.commit()
    return cfg


def status_integracao(instituicao_id: int) -> dict:
    cfg = obter_config(instituicao_id)
    membros = MembroEquipe.query.filter_by(
        instituicao_id=instituicao_id, ativo=True
    ).all()
    com_email = [m for m in membros if m.tem_agenda_email]
    passos = set(cfg.lista_passos_ok())

    checks = {
        "client": bool((cfg.client_id or "").strip()),
        "secret": secret_configurado(),
        "redirect": bool((cfg.redirect_uri or "").strip()),
        "token": bool((cfg.refresh_token or "").strip()),
        "equipe_emails": len(com_email) > 0,
        "teste_ok": bool(cfg.ultimo_teste_ok),
        "ativo": bool(cfg.ativo),
    }

    auto = set(passos)
    if checks["client"]:
        auto.update({"1", "2", "3"})
    if checks["client"] and checks["secret"]:
        auto.add("4")
    if checks["token"]:
        auto.add("5")
    if checks["ativo"] and checks["token"]:
        auto.add("6")

    return {
        "cfg": cfg,
        "checks": checks,
        "passos_ok": sorted(auto, key=lambda x: int(x) if x.isdigit() else 99),
        "membros_agenda": com_email,
        "membros_sem_email": [m for m in membros if not m.tem_agenda_email],
        "secret_env": secret_configurado(),
        "redirect_uri": cfg.redirect_uri or redirect_uri_padrao(),
        "pronto_oauth": checks["client"] and checks["secret"],
        "conectado": checks["token"],
    }


def salvar_credenciais(
    instituicao_id: int,
    *,
    client_id: str,
    redirect_uri: str | None = None,
    ativo: bool | None = None,
    sincronizar_ao_confirmar: bool | None = None,
) -> GoogleConfig:
    cfg = obter_config(instituicao_id)
    cfg.client_id = (client_id or "").strip()
    cfg.redirect_uri = (redirect_uri or redirect_uri_padrao()).strip()
    if ativo is not None:
        cfg.ativo = bool(ativo)
    if sincronizar_ao_confirmar is not None:
        cfg.sincronizar_ao_confirmar = bool(sincronizar_ao_confirmar)
    if cfg.client_id and secret_configurado():
        cfg.marcar_passo("4", True)
    db.session.commit()
    return cfg


def marcar_passo_manual(instituicao_id: int, passo: str, ok: bool = True) -> GoogleConfig:
    cfg = obter_config(instituicao_id)
    cfg.marcar_passo(passo, ok)
    db.session.commit()
    return cfg


def montar_url_autorizacao(instituicao_id: int) -> str | None:
    cfg = obter_config(instituicao_id)
    if not cfg.client_id or not secret_configurado():
        return None
    params = {
        "client_id": cfg.client_id,
        "redirect_uri": cfg.redirect_uri or redirect_uri_padrao(),
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


def trocar_code_por_tokens(instituicao_id: int, code: str) -> dict:
    import requests

    cfg = obter_config(instituicao_id)
    secret = (os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip()
    if not cfg.client_id or not secret:
        return {"ok": False, "mensagem": "Client ID ou GOOGLE_CLIENT_SECRET ausentes."}

    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": cfg.client_id,
            "client_secret": secret,
            "redirect_uri": cfg.redirect_uri or redirect_uri_padrao(),
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    data = resp.json()
    if resp.status_code >= 400 or "refresh_token" not in data and "access_token" not in data:
        erro = data.get("error_description") or data.get("error") or resp.text
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = str(erro)[:400]
        db.session.commit()
        return {"ok": False, "mensagem": f"Google recusou o código: {erro}"}

    if data.get("refresh_token"):
        cfg.refresh_token = data["refresh_token"]
    if data.get("access_token"):
        cfg.access_token = data["access_token"]
        expires = int(data.get("expires_in") or 3600)
        cfg.token_expiry = datetime.utcnow() + timedelta(seconds=expires - 60)

    # Descobre e-mail da conta
    try:
        info = requests.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {cfg.access_token}"},
            timeout=20,
        ).json()
        cfg.conta_teste = (info.get("email") or "")[:255]
    except Exception:
        pass

    cfg.ultimo_teste_em = datetime.utcnow()
    cfg.ultimo_teste_ok = True
    cfg.ultimo_teste_msg = (
        f"Gmail conectado"
        + (f": {cfg.conta_teste}" if cfg.conta_teste else "")
        + ". Pode ativar a sincronização."
    )
    cfg.marcar_passo("5", True)
    db.session.commit()
    return {"ok": True, "mensagem": cfg.ultimo_teste_msg}


def _refresh_access_token(cfg: GoogleConfig) -> str | None:
    import requests

    secret = (os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip()
    if not cfg.refresh_token or not cfg.client_id or not secret:
        return None
    if cfg.access_token and cfg.token_expiry and cfg.token_expiry > datetime.utcnow():
        return cfg.access_token

    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": cfg.client_id,
            "client_secret": secret,
            "refresh_token": cfg.refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    data = resp.json()
    if "access_token" not in data:
        return None
    cfg.access_token = data["access_token"]
    expires = int(data.get("expires_in") or 3600)
    cfg.token_expiry = datetime.utcnow() + timedelta(seconds=expires - 60)
    db.session.commit()
    return cfg.access_token


def testar_configuracao(instituicao_id: int) -> dict:
    import requests

    cfg = obter_config(instituicao_id)
    if not cfg.client_id or not secret_configurado():
        msg = "Preencha Client ID e GOOGLE_CLIENT_SECRET no .env / formulário."
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = msg
        db.session.commit()
        return {"ok": False, "mensagem": msg}
    if not cfg.refresh_token:
        msg = "Ainda não autorizou o Gmail. Vá ao passo 5 e clique em Conectar Gmail."
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = msg
        db.session.commit()
        return {"ok": False, "mensagem": msg}

    token = _refresh_access_token(cfg)
    if not token:
        msg = "Não foi possível renovar o token. Conecte o Gmail novamente (passo 5)."
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = msg
        db.session.commit()
        return {"ok": False, "mensagem": msg}

    resp = requests.get(
        "https://www.googleapis.com/calendar/v3/users/me/calendarList",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if resp.status_code >= 400:
        msg = f"API Calendar respondeu {resp.status_code}: {resp.text[:200]}"
        cfg.ultimo_teste_em = datetime.utcnow()
        cfg.ultimo_teste_ok = False
        cfg.ultimo_teste_msg = msg[:400]
        db.session.commit()
        return {"ok": False, "mensagem": msg}

    cfg.ultimo_teste_em = datetime.utcnow()
    cfg.ultimo_teste_ok = True
    cfg.ultimo_teste_msg = "Calendar API OK — lista de agendas acessível."
    cfg.marcar_passo("6", True)
    db.session.commit()
    return {"ok": True, "mensagem": cfg.ultimo_teste_msg}


def _corpo_evento_visita(visita: Visita) -> dict:
    inicio = datetime.combine(visita.data, visita.hora)
    fim = inicio + timedelta(hours=1)
    convidados = []
    for m in visita.membros_lista:
        if m.tem_agenda_email:
            convidados.append({"email": m.email_outlook.strip()})

    return {
        "summary": f"Visita escolar — {visita.nome_aluno or visita.protocolo}",
        "description": (
            f"Protocolo: {visita.protocolo}\n"
            f"Status: {visita.status}\n"
            f"Série: {visita.serie_rotulo}\n"
            f"Mãe: {visita.nome_mae or '—'}\n"
            f"Pai: {visita.nome_pai or '—'}\n"
            f"Tel: {visita.telefone_contato or '—'}\n"
            f"Quem recebe: {visita.membros_nomes or '—'}\n"
            f"Origem: Agenda Escolar"
        ),
        "start": {"dateTime": inicio.isoformat(), "timeZone": "America/Sao_Paulo"},
        "end": {"dateTime": fim.isoformat(), "timeZone": "America/Sao_Paulo"},
        "attendees": convidados,
    }


def sincronizar_visita_gmail(visita: Visita) -> dict:
    """Cria/atualiza evento no Gmail (somente visitas confirmadas)."""
    return criar_evento_visita(visita)


def criar_evento_visita(visita: Visita) -> dict:
    """Cria/atualiza evento na agenda Gmail — só quando a visita está confirmada."""
    import requests

    cfg = obter_config(visita.instituicao_id)
    if not cfg.ativo or not cfg.sincronizar_ao_confirmar:
        return {"ok": False, "mensagem": "Integração Gmail inativa ou sync desligado."}
    if visita.status != "confirmada":
        return {"ok": False, "mensagem": "Só sobe para o Gmail após confirmar a visita."}
    token = _refresh_access_token(cfg)
    if not token:
        return {"ok": False, "mensagem": "Sem token Gmail válido."}

    corpo = _corpo_evento_visita(visita)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    event_id = (visita.google_event_id or "").strip()
    if event_id:
        resp = requests.patch(
            f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{event_id}"
            "?sendUpdates=all",
            headers=headers,
            json=corpo,
            timeout=30,
        )
        if resp.status_code == 404:
            event_id = ""
        elif resp.status_code >= 400:
            return {
                "ok": False,
                "mensagem": f"Falha ao atualizar evento: {resp.status_code} {resp.text[:180]}",
            }
        else:
            ev = resp.json()
            visita.google_event_id = (ev.get("id") or event_id)[:255]
            visita.limpar_alerta_ausencia_gmail()
            db.session.commit()
            return {
                "ok": True,
                "mensagem": "Evento atualizado no Gmail Calendar.",
                "event_id": visita.google_event_id,
                "html_link": ev.get("htmlLink"),
            }

    resp = requests.post(
        "https://www.googleapis.com/calendar/v3/calendars/primary/events"
        "?sendUpdates=all",
        headers=headers,
        json=corpo,
        timeout=30,
    )
    if resp.status_code >= 400:
        return {
            "ok": False,
            "mensagem": f"Falha ao criar evento: {resp.status_code} {resp.text[:180]}",
        }
    ev = resp.json()
    visita.google_event_id = (ev.get("id") or "")[:255]
    visita.limpar_alerta_ausencia_gmail()
    db.session.commit()
    return {
        "ok": True,
        "mensagem": "Evento criado no Gmail Calendar.",
        "event_id": visita.google_event_id,
        "html_link": ev.get("htmlLink"),
    }


def remover_evento_visita(visita: Visita) -> dict:
    """Remove o evento do Gmail (cancelamento / recusa)."""
    import requests

    event_id = (visita.google_event_id or "").strip()
    if not event_id:
        return {"ok": True, "mensagem": "Sem evento Gmail vinculado."}

    cfg = obter_config(visita.instituicao_id)
    token = _refresh_access_token(cfg)
    if not token:
        return {"ok": False, "mensagem": "Sem token Gmail válido."}

    resp = requests.delete(
        f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{event_id}"
        "?sendUpdates=all",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if resp.status_code not in (200, 204, 404, 410):
        return {
            "ok": False,
            "mensagem": f"Falha ao remover evento: {resp.status_code} {resp.text[:160]}",
        }
    visita.google_event_id = ""
    db.session.commit()
    return {"ok": True, "mensagem": "Evento removido do Gmail."}


def _token_valido(instituicao_id: int) -> tuple[GoogleConfig | None, str | None, str | None]:
    """Retorna (cfg, token, erro)."""
    cfg = obter_config(instituicao_id)
    if not cfg.refresh_token:
        return cfg, None, "Gmail ainda não conectado (passo 5)."
    token = _refresh_access_token(cfg)
    if not token:
        return cfg, None, "Token Gmail inválido. Conecte novamente."
    return cfg, token, None


def _parse_evento_horario(item: dict) -> tuple[datetime | None, datetime | None, bool]:
    """Retorna (inicio, fim, dia_inteiro) em America/Sao_Paulo."""
    start = item.get("start") or {}
    end = item.get("end") or {}
    if start.get("date"):
        d0 = date.fromisoformat(start["date"])
        d1 = date.fromisoformat(end.get("date") or start["date"])
        ini = datetime.combine(d0, time.min, tzinfo=TZ_SP)
        fim = datetime.combine(d1, time.min, tzinfo=TZ_SP)
        return ini, fim, True
    if start.get("dateTime"):
        ini = datetime.fromisoformat(start["dateTime"].replace("Z", "+00:00")).astimezone(TZ_SP)
        if end.get("dateTime"):
            fim = datetime.fromisoformat(end["dateTime"].replace("Z", "+00:00")).astimezone(TZ_SP)
        else:
            fim = ini + timedelta(hours=1)
        return ini, fim, False
    return None, None, False


def listar_eventos_primary(
    instituicao_id: int,
    data_ini: date,
    data_fim: date,
    *,
    incluir_cancelados: bool = False,
) -> dict:
    """Lista eventos da agenda principal da conta Gmail conectada."""
    import requests

    cfg, token, erro = _token_valido(instituicao_id)
    if erro:
        return {"ok": False, "mensagem": erro, "eventos": []}

    time_min = datetime.combine(data_ini, time.min, tzinfo=TZ_SP).isoformat()
    time_max = datetime.combine(data_fim + timedelta(days=1), time.min, tzinfo=TZ_SP).isoformat()
    eventos: list[dict] = []
    page_token = None

    while True:
        params = {
            "timeMin": time_min,
            "timeMax": time_max,
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 250,
            "showDeleted": "true" if incluir_cancelados else "false",
        }
        if page_token:
            params["pageToken"] = page_token
        resp = requests.get(
            "https://www.googleapis.com/calendar/v3/calendars/primary/events",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=30,
        )
        if resp.status_code >= 400:
            return {
                "ok": False,
                "mensagem": f"Falha ao listar eventos: {resp.status_code} {resp.text[:180]}",
                "eventos": [],
            }
        data = resp.json()
        for item in data.get("items") or []:
            status_ev = item.get("status") or ""
            if status_ev == "cancelled" and not incluir_cancelados:
                continue
            if status_ev == "cancelled" and incluir_cancelados:
                eventos.append(
                    {
                        "id": item.get("id"),
                        "titulo": (item.get("summary") or "").strip(),
                        "descricao": (item.get("description") or "").strip(),
                        "cancelado": True,
                        "dia": None,
                    }
                )
                continue
            ini, fim, dia_inteiro = _parse_evento_horario(item)
            if not ini:
                continue
            eventos.append(
                {
                    "id": item.get("id"),
                    "titulo": (item.get("summary") or "(sem título)").strip(),
                    "descricao": (item.get("description") or "").strip(),
                    "inicio": ini,
                    "fim": fim,
                    "dia": ini.date(),
                    "dia_inteiro": dia_inteiro,
                    "html_link": item.get("htmlLink") or "",
                    "email": (cfg.conta_teste or "primary").lower(),
                    "origem": "conta_conectada",
                    "cancelado": False,
                }
            )
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return {
        "ok": True,
        "mensagem": f"{len(eventos)} compromisso(s) na conta conectada.",
        "eventos": eventos,
        "conta": cfg.conta_teste or "",
    }


def consultar_freebusy(
    instituicao_id: int,
    calendarios: list[str],
    data_ini: date,
    data_fim: date,
) -> dict:
    """Consulta intervalos ocupados (freeBusy) para e-mails/calendários."""
    import requests

    cfg, token, erro = _token_valido(instituicao_id)
    if erro:
        return {"ok": False, "mensagem": erro, "por_calendario": {}}

    ids = sorted({(e or "").strip().lower() for e in calendarios if "@" in (e or "")})
    if not ids:
        return {"ok": True, "mensagem": "Nenhum e-mail para consultar.", "por_calendario": {}}

    time_min = datetime.combine(data_ini, time.min, tzinfo=TZ_SP).isoformat()
    time_max = datetime.combine(data_fim + timedelta(days=1), time.min, tzinfo=TZ_SP).isoformat()
    resp = requests.post(
        "https://www.googleapis.com/calendar/v3/freeBusy",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={
            "timeMin": time_min,
            "timeMax": time_max,
            "timeZone": "America/Sao_Paulo",
            "items": [{"id": cid} for cid in ids],
        },
        timeout=30,
    )
    if resp.status_code >= 400:
        return {
            "ok": False,
            "mensagem": f"FreeBusy falhou: {resp.status_code} {resp.text[:180]}",
            "por_calendario": {},
        }

    raw = resp.json().get("calendars") or {}
    por: dict[str, dict] = {}
    for cid in ids:
        bloco = raw.get(cid) or {}
        erros = bloco.get("errors") or []
        busy_raw = bloco.get("busy") or []
        intervalos = []
        for b in busy_raw:
            try:
                ini = datetime.fromisoformat(b["start"].replace("Z", "+00:00")).astimezone(TZ_SP)
                fim = datetime.fromisoformat(b["end"].replace("Z", "+00:00")).astimezone(TZ_SP)
                intervalos.append({"inicio": ini, "fim": fim, "dia": ini.date()})
            except Exception:
                continue
        por[cid] = {
            "email": cid,
            "ok": not erros,
            "erro": (erros[0].get("reason") if erros else None),
            "mensagem_erro": (
                "Agenda não compartilhada com a conta conectada — peça para "
                f"compartilhar free/busy ou a agenda com {cfg.conta_teste or 'a conta Gmail'}."
                if erros
                else None
            ),
            "intervalos": intervalos,
        }
    return {"ok": True, "mensagem": "Consulta freeBusy OK.", "por_calendario": por}


def montar_reservas_gmail(
    instituicao_id: int,
    data_ini: date | None = None,
    data_fim: date | None = None,
) -> dict:
    """
    Monta visão de dias reservados:
    - eventos detalhados da conta Gmail conectada
    - blocos ocupados (freeBusy) dos e-mails da equipe
    """
    hoje = date.today()
    data_ini = data_ini or hoje
    data_fim = data_fim or (hoje + timedelta(days=60))
    if data_fim < data_ini:
        data_ini, data_fim = data_fim, data_ini

    cfg = obter_config(instituicao_id)
    membros = MembroEquipe.query.filter_by(
        instituicao_id=instituicao_id, ativo=True
    ).all()
    emails_equipe = [
        m.email_outlook.strip().lower()
        for m in membros
        if m.tem_agenda_email
    ]
    conta = (cfg.conta_teste or "").strip().lower()

    prim = listar_eventos_primary(instituicao_id, data_ini, data_fim)
    if not prim.get("ok"):
        return {
            "ok": False,
            "mensagem": prim.get("mensagem") or "Não foi possível ler a agenda.",
            "data_ini": data_ini,
            "data_fim": data_fim,
            "conta": conta,
            "pessoas": [],
            "dias": [],
            "atualizado_em": datetime.now(TZ_SP),
            "avisos_sync": [],
        }

    emails_fb = [e for e in emails_equipe if e and e != conta]
    fb = consultar_freebusy(instituicao_id, emails_fb, data_ini, data_fim) if emails_fb else {
        "ok": True,
        "por_calendario": {},
    }

    pessoas: list[dict] = []
    # Conta conectada
    eventos_conta = prim.get("eventos") or []
    dias_conta: dict[date, list] = {}
    for ev in eventos_conta:
        dias_conta.setdefault(ev["dia"], []).append(ev)
    pessoas.append(
        {
            "nome": f"Conta conectada ({conta})" if conta else "Conta Gmail conectada",
            "email": conta,
            "tipo": "conectada",
            "ok": True,
            "mensagem": None,
            "eventos": eventos_conta,
            "por_dia": [
                {"dia": d, "itens": dias_conta[d]}
                for d in sorted(dias_conta.keys())
            ],
            "qtd_dias": len(dias_conta),
            "qtd_itens": len(eventos_conta),
        }
    )

    email_para_membro = {
        (m.email_outlook or "").strip().lower(): m for m in membros if m.tem_agenda_email
    }
    for email in emails_fb:
        info = (fb.get("por_calendario") or {}).get(email) or {}
        m = email_para_membro.get(email)
        nome = m.nome if m else email
        intervalos = info.get("intervalos") or []
        por_dia: dict[date, list] = {}
        for it in intervalos:
            por_dia.setdefault(it["dia"], []).append(
                {
                    "titulo": "Ocupado (Gmail)",
                    "inicio": it["inicio"],
                    "fim": it["fim"],
                    "dia": it["dia"],
                    "dia_inteiro": False,
                    "html_link": "",
                    "email": email,
                    "origem": "freebusy",
                }
            )
        pessoas.append(
            {
                "nome": nome,
                "email": email,
                "tipo": "equipe",
                "ok": bool(info.get("ok", False)),
                "mensagem": info.get("mensagem_erro"),
                "eventos": [x for itens in por_dia.values() for x in itens],
                "por_dia": [
                    {"dia": d, "itens": por_dia[d]} for d in sorted(por_dia.keys())
                ],
                "qtd_dias": len(por_dia),
                "qtd_itens": len(intervalos),
            }
        )

    # Índice por dia (visão consolidada)
    dias_map: dict[date, list] = {}
    for p in pessoas:
        for bloco in p["por_dia"]:
            dias_map.setdefault(bloco["dia"], []).append(
                {
                    "pessoa": p["nome"],
                    "email": p["email"],
                    "itens": bloco["itens"],
                }
            )
    dias = [{"dia": d, "pessoas": dias_map[d]} for d in sorted(dias_map.keys())]

    ids_gmail = {ev.get("id") for ev in eventos_conta if ev.get("id")}
    avisos_sync = reconciliar_eventos_apagados_no_gmail(
        instituicao_id, ids_gmail, data_ini, data_fim
    )

    return {
        "ok": True,
        "mensagem": prim.get("mensagem") or "OK",
        "data_ini": data_ini,
        "data_fim": data_fim,
        "conta": conta,
        "pessoas": pessoas,
        "dias": dias,
        "atualizado_em": datetime.now(TZ_SP),
        "avisos_sync": avisos_sync,
        "aviso_equipe": (
            "Para ver compromissos de outros Gmails da equipe, cada pessoa precisa "
            f"compartilhar a agenda (ou free/busy) com {conta or 'a conta conectada'}."
            if emails_fb
            else None
        ),
    }


def verificar_exclusoes_gmail(instituicao_id: int) -> list[str]:
    """
    Se o evento sumiu no Gmail: mantém visita confirmada, marca ausentes em
    vermelho e, se ninguém ativo restar, alerta para alguém assumir.
    """
    cfg = obter_config(instituicao_id)
    if not cfg.ativo or not cfg.refresh_token:
        return []

    visitas = (
        Visita.query.filter(
            Visita.instituicao_id == instituicao_id,
            Visita.status == "confirmada",
        ).all()
    )
    # Só visitas que já tiveram sync (event id) ou ainda têm equipe marcada
    candidatas = [
        v
        for v in visitas
        if (v.google_event_id or "").strip() or v.membros_lista
    ]
    if not candidatas:
        return []

    data_ini = min(v.data for v in candidatas)
    data_fim = max(v.data for v in candidatas)
    prim = listar_eventos_primary(
        instituicao_id, data_ini, data_fim, incluir_cancelados=True
    )
    ativos = [
        ev for ev in (prim.get("eventos") or []) if not ev.get("cancelado")
    ]
    cancelados = [
        ev for ev in (prim.get("eventos") or []) if ev.get("cancelado")
    ]
    ids_ativos = {ev["id"] for ev in ativos if ev.get("id")}
    ids_cancelados = {ev["id"] for ev in cancelados if ev.get("id")}

    avisos: list[str] = []
    mudou = False

    for v in candidatas:
        eid = (v.google_event_id or "").strip()
        protocolo = v.protocolo or ""
        apagado = False

        if eid:
            if eid in ids_ativos:
                continue
            if eid in ids_cancelados or not _evento_ainda_existe(instituicao_id, eid):
                apagado = True
        else:
            # Órfão: id já tinha sido limpo, mas equipe continua marcada.
            # Só age se achar o evento cancelado com o protocolo na descrição/título.
            if not protocolo or not v.membros_lista:
                continue
            for ev in cancelados:
                blob = f"{ev.get('titulo') or ''} {ev.get('descricao') or ''}"
                if protocolo in blob:
                    apagado = True
                    break
            if not apagado:
                continue

        if not apagado:
            continue

        # Já processado (evento limpo + alerta registrado) — não repetir
        if not eid and v.tem_alerta_gmail:
            continue

        # Visita confirmada permanece — pai já foi avisado.
        # Marca quem se ausentou (conta Gmail conectada) em vermelho.
        conta = (cfg.conta_teste or "").strip().lower()
        membros = list(v.membros_lista)
        if not membros:
            v.google_event_id = ""
            v.gmail_precisa_assumir = True
            mudou = True
            avisos.append(
                f"Gmail: evento da visita {protocolo} foi removido "
                f"({v.data.strftime('%d/%m/%Y')} {v.hora.strftime('%H:%M')}). "
                "A visita segue confirmada — indique quem recebe."
            )
            continue

        ids_marcar = [
            m.id
            for m in membros
            if conta and (m.email_outlook or "").strip().lower() == conta
        ]
        if not ids_marcar:
            # Evento da agenda da escola sumiu: marca todos os designados como ausentes
            ids_marcar = [m.id for m in membros]

        v.google_event_id = ""
        v.registrar_ausencia_gmail(ids_marcar)
        mudou = True
        nomes_aus = ", ".join(
            m.nome for m in membros if m.id in set(ids_marcar)
        ) or "—"
        quando = f"{v.data.strftime('%d/%m/%Y')} {v.hora.strftime('%H:%M')}"
        if v.gmail_precisa_assumir:
            avisos.append(
                f"ALERTA: {nomes_aus} ausente(s) no Gmail na visita {protocolo} ({quando}). "
                "A visita continua confirmada para o responsável — alguém da equipe precisa assumir."
            )
        else:
            avisos.append(
                f"Gmail: {nomes_aus} ausente(s) na visita {protocolo} ({quando}). "
                "A visita segue confirmada com o restante da equipe."
            )

    if mudou:
        db.session.commit()
    return avisos


def reconciliar_eventos_apagados_no_gmail(
    instituicao_id: int,
    ids_ainda_no_gmail: set,
    data_ini: date,
    data_fim: date,
) -> list[str]:
    """Compat: usa a verificação completa por instituição."""
    return verificar_exclusoes_gmail(instituicao_id)


def _evento_ainda_existe(instituicao_id: int, event_id: str) -> bool:
    import requests

    _, token, erro = _token_valido(instituicao_id)
    if erro or not token:
        return True  # não assume exclusão se não conseguir checar
    resp = requests.get(
        f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{event_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=20,
    )
    if resp.status_code in (404, 410):
        return False
    if resp.status_code >= 400:
        return True
    data = resp.json()
    return data.get("status") != "cancelled"


def horario_ocupado_gmail(
    instituicao_id: int,
    emails: list[str],
    data_v: date,
    hora_v: time,
    *,
    minutos: int = 60,
) -> list[dict]:
    """
    Verifica se e-mails estão ocupados no Gmail no intervalo da visita.
    Retorna lista de conflitos: [{email, motivo, inicio, fim}].
    """
    emails_ok = sorted({(e or "").strip().lower() for e in emails if "@" in (e or "")})
    if not emails_ok:
        return []

    cfg, token, erro = _token_valido(instituicao_id)
    if erro or not cfg or not cfg.ativo:
        return []

    ini = datetime.combine(data_v, hora_v, tzinfo=TZ_SP)
    fim = ini + timedelta(minutes=minutos)
    conta = (cfg.conta_teste or "").strip().lower()

    conflitos: list[dict] = []

    # Conta conectada: checa eventos detalhados (mais confiável)
    if conta and conta in emails_ok:
        prim = listar_eventos_primary(instituicao_id, data_v, data_v)
        for ev in prim.get("eventos") or []:
            if ev["inicio"] < fim and ev["fim"] > ini:
                conflitos.append(
                    {
                        "email": conta,
                        "motivo": ev["titulo"],
                        "inicio": ev["inicio"],
                        "fim": ev["fim"],
                    }
                )

    outros = [e for e in emails_ok if e != conta]
    if outros:
        fb = consultar_freebusy(instituicao_id, outros, data_v, data_v)
        for email, info in (fb.get("por_calendario") or {}).items():
            if not info.get("ok"):
                continue
            for it in info.get("intervalos") or []:
                if it["inicio"] < fim and it["fim"] > ini:
                    conflitos.append(
                        {
                            "email": email,
                            "motivo": "Compromisso na agenda Gmail",
                            "inicio": it["inicio"],
                            "fim": it["fim"],
                        }
                    )
    return conflitos
