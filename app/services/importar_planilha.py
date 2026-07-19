"""Importa a planilha de demonstração (Excel da escola) para a base."""
from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path

from sqlalchemy import func, select

from app.extensions import db
from app.models import (
    Instituicao,
    MembroEquipe,
    Responsavel,
    Visita,
    faixa_da_serie,
)

# Caminhos candidatos da planilha
PLANILHA_CANDIDATOS = [
    Path(r"c:\Users\adria\Downloads\Teste app.xlsx"),
    Path(__file__).resolve().parents[2] / "dados" / "Teste app.xlsx",
    Path(__file__).resolve().parents[2] / "Teste app.xlsx",
]


def _achar_planilha() -> Path | None:
    for p in PLANILHA_CANDIDATOS:
        if p.is_file():
            return p
    return None


def _parse_data(valor) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    try:
        return datetime.strptime(str(valor)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _map_serie(texto: str | None) -> str:
    t = (texto or "").strip().upper().replace("º", "").replace("°", "")
    t = t.replace(" ANO", "ANO").replace(" ", "")
    mapa = {
        "G1": "G1",
        "G2": "G2",
        "G3": "G3",
        "G4": "G4",
        "G5": "G5",
        "1ANO": "1ano",
        "2ANO": "2ano",
        "3ANO": "3ano",
        "4ANO": "4ano",
        "5ANO": "5ano",
        "6ANO": "6ano",
        "7ANO": "7ano",
        "8ANO": "8ano",
        "9ANO": "9ano",
    }
    return mapa.get(t, "outra")


def _map_periodo(texto: str | None) -> str:
    t = (texto or "").strip().lower()
    if "manh" in t:
        return "manha"
    if "tard" in t:
        return "tarde"
    if "ambos" in t:
        return "ambos"
    return "ambos"


def _map_unidade(texto: str | None) -> str:
    t = (texto or "").strip().lower()
    if "2" in t:
        return "unidade_2"
    if "1" in t or "carlitos" in t:
        return "unidade_1"
    return "outra"


def _map_origem(texto: str | None) -> str:
    t = (texto or "").strip().lower()
    if "telefone" in t or "fone" in t:
        return "telefone"
    if "site" in t or "internet" in t:
        return "site"
    if "indica" in t:
        return "indicacao"
    if "rede" in t or "instagram" in t or "facebook" in t:
        return "redes"
    if "presencial" in t:
        return "presencial"
    return "outro" if t else "telefone"


def _map_presente(texto: str | None) -> str:
    t = (texto or "").strip().lower()
    if t in ("ok", "sim", "presente", "s"):
        return "ok"
    if t.startswith("n") or "não" in t or "nao" in t:
        return "nao"
    return ""


def _map_resultado(retorno, motivo) -> str:
    """Coluna 'Data de Retorno' na planilha às vezes traz 'Matriculado'."""
    if retorno is None:
        ret = ""
    elif isinstance(retorno, (date, datetime)):
        ret = "reserva"
    else:
        ret = str(retorno).strip().lower()

    mot = (str(motivo).strip().lower() if motivo else "")

    if "matricul" in ret:
        return "matriculado"
    if ret == "reserva" or isinstance(retorno, (date, datetime)):
        return "reserva"
    if mot and ("não quis" in mot or "nao quis" in mot or "desist" in mot):
        return "desistiu"
    if ret:
        return "outro"
    if mot:
        return "desistiu"
    return "em_analise"


def _membro_por_nome(inst_id: int, nome: str) -> MembroEquipe | None:
    nome = (nome or "").strip()
    if not nome:
        return None
    m = MembroEquipe.query.filter(
        MembroEquipe.instituicao_id == inst_id,
        func.lower(MembroEquipe.nome) == nome.lower(),
    ).first()
    if m:
        return m
    m = MembroEquipe(
        instituicao_id=inst_id,
        nome=nome.title(),
        cargo="pedagogico",
        setores="infantil,anos_iniciais,anos_finais,medio,outra",
        ativo=True,
    )
    db.session.add(m)
    db.session.flush()
    return m


def _responsavel(mae: str, telefone: str, pai: str) -> Responsavel:
    tel = (telefone or "").strip()[:40]
    email_base = "".join(ch for ch in tel if ch.isdigit()) or "semtel"
    email = f"planilha.{email_base}@demo.local"
    # desambigua se já existir com outra mãe
    r = Responsavel.query.filter_by(email=email).first()
    nome = (mae or pai or "Responsável planilha").strip()[:180] or "Responsável"
    if r:
        r.nome = nome
        if tel:
            r.telefone = tel
        return r
    # se e-mail colidir por telefone compartilhado, cria sufixo
    n = 1
    email_try = email
    while Responsavel.query.filter_by(email=email_try).first():
        n += 1
        email_try = f"planilha.{email_base}.{n}@demo.local"
    r = Responsavel(nome=nome, email=email_try, telefone=tel)
    r.set_senha("demo1234")
    db.session.add(r)
    db.session.flush()
    return r


def importar_planilha_demo(app=None, forcar: bool = False) -> dict:
    """
    Importa visitas da planilha Excel.
    Evita duplicar se já houver protocolos PLAN-YYYY...
    """
    path = _achar_planilha()
    if not path:
        return {"ok": False, "motivo": "planilha_nao_encontrada"}

    try:
        from openpyxl import load_workbook
    except ImportError:
        return {"ok": False, "motivo": "openpyxl_ausente"}

    ja = db.session.scalar(
        select(func.count()).select_from(Visita).where(Visita.protocolo.like("PLAN-%"))
    )
    if ja and not forcar:
        return {"ok": True, "motivo": "ja_importado", "total": int(ja)}

    if forcar and ja:
        # remove import anterior
        antigas = Visita.query.filter(Visita.protocolo.like("PLAN-%")).all()
        for v in antigas:
            v.limpar_membros()
            db.session.delete(v)
        db.session.commit()

    inst = Instituicao.query.filter_by(ativo=True).first()
    if not inst:
        return {"ok": False, "motivo": "sem_instituicao"}

    wb = load_workbook(path, data_only=True)
    ws = wb.active

    criadas = 0
    hora_base = time(9, 0)
    # Contador por dia para variar horário
    por_dia: dict[date, int] = {}

    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not row or not any(row):
            continue
        (
            col_visita,
            crianca,
            mae,
            telefone,
            pai,
            serie,
            periodo,
            ano_pret,
            unidade,
            nasc,
            idade,
            orientadora,
            presente,
            origem,
            reserva,
            posicao,
            retorno,
            motivo,
        ) = (list(row) + [None] * 18)[:18]

        data_v = _parse_data(col_visita)
        if not data_v or not crianca:
            continue

        seq = por_dia.get(data_v, 0)
        por_dia[data_v] = seq + 1
        # 09:00, 10:00, 11:00, 14:00, 15:00…
        slots = [time(9, 0), time(10, 0), time(11, 0), time(14, 0), time(15, 0), time(16, 0)]
        hora_v = slots[seq % len(slots)]

        resp = _responsavel(str(mae or ""), str(telefone or ""), str(pai or ""))
        serie_cod = _map_serie(str(serie) if serie is not None else "")
        resultado = _map_resultado(retorno, motivo)
        presente_cod = _map_presente(str(presente) if presente is not None else "")

        # Status: se tem resultado/presente → realizada; senão confirmada
        status = "realizada" if (resultado or presente_cod) else "confirmada"

        protocolo = f"PLAN-{data_v.strftime('%Y%m%d')}-{criadas + 1:04d}"
        # evita colisão
        while Visita.query.filter_by(protocolo=protocolo).first():
            criadas += 1
            protocolo = f"PLAN-{data_v.strftime('%Y%m%d')}-{criadas + 1:04d}"

        data_reserva = None
        posicao_txt = None
        if isinstance(reserva, (date, datetime)):
            data_reserva = _parse_data(reserva)
        elif reserva not in (None, ""):
            posicao_txt = str(reserva).strip()[:120]
        if posicao not in (None, ""):
            extra = str(posicao).strip()[:120]
            posicao_txt = f"{posicao_txt} · {extra}" if posicao_txt else extra

        visita = Visita(
            instituicao_id=inst.id,
            responsavel_id=resp.id,
            protocolo=protocolo,
            data=data_v,
            hora=hora_v,
            faixa=faixa_da_serie(serie_cod),
            nome_aluno=str(crianca).strip()[:180],
            nome_mae=(str(mae).strip()[:180] if mae else None),
            nome_pai=(str(pai).strip()[:180] if pai else None),
            telefone_contato=(str(telefone).strip()[:40] if telefone else None),
            serie_pretendida=serie_cod,
            periodo_pretendido=_map_periodo(str(periodo) if periodo else ""),
            ano_pretendido=str(int(ano_pret)) if ano_pret not in (None, "") else None,
            unidade=_map_unidade(str(unidade) if unidade else ""),
            data_nascimento=_parse_data(nasc),
            idade_aluno=str(idade) if idade not in (None, "") else None,
            origem_contato=_map_origem(str(origem) if origem else ""),
            status=status,
            presente=presente_cod,
            data_reserva=data_reserva,
            posicao=posicao_txt,
            resultado=resultado,
            motivo_aceite=(
                "Matriculado após visita"
                if resultado == "matriculado"
                else ("Reserva efetuada" if resultado == "reserva" else None)
            ),
            motivo_desistencia=(str(motivo).strip()[:2000] if motivo else None),
            pontos_melhoria=(
                "Reforçar acompanhamento pós-visita"
                if resultado == "desistiu"
                else (
                    "Manter clareza sobre vagas e valores"
                    if resultado == "matriculado"
                    else None
                )
            ),
        )
        db.session.add(visita)
        db.session.flush()

        membro = _membro_por_nome(inst.id, str(orientadora) if orientadora else "")
        if membro:
            visita.definir_membros([membro])

        criadas += 1

    db.session.commit()
    if app:
        app.logger.info("Planilha importada: %s visitas (%s)", criadas, path)
    return {"ok": True, "motivo": "importado", "total": criadas, "arquivo": str(path)}
