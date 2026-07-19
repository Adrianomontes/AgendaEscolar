"""Indicadores, análise SWOT e exportação Excel das visitas."""
from __future__ import annotations

from collections import Counter
from datetime import date
from io import BytesIO

from app.models import RESULTADOS, SERIES_PRETENDIDAS, STATUS_VISITA, Visita


def filtrar_visitas(
    visitas: list[Visita],
    *,
    data_inicio: date | None = None,
    data_fim: date | None = None,
    status: str | None = None,
) -> list[Visita]:
    saida = []
    for v in visitas:
        if data_inicio and v.data < data_inicio:
            continue
        if data_fim and v.data > data_fim:
            continue
        if status and v.status != status:
            continue
        saida.append(v)
    return saida


def _rotulo_serie(codigo: str | None) -> str:
    return dict(SERIES_PRETENDIDAS).get(codigo or "", codigo or "Não informado")


def _rotulo_resultado(codigo: str | None) -> str:
    return dict(RESULTADOS).get(codigo or "", codigo or "Sem resultado")


def montar_indicadores(visitas: list[Visita]) -> dict:
    total = len(visitas)
    por_status = Counter(v.status for v in visitas)
    por_serie = Counter(_rotulo_serie(v.serie_pretendida) for v in visitas)
    por_resultado = Counter(
        _rotulo_resultado(v.resultado) for v in visitas if v.resultado
    )
    presentes = sum(1 for v in visitas if (v.presente or "") == "ok")
    ausentes = sum(1 for v in visitas if (v.presente or "") == "nao")
    aceites = sum(
        1 for v in visitas if v.resultado in ("matriculado", "reserva")
    )
    recusas = sum(
        1
        for v in visitas
        if v.status == "recusada" or v.resultado == "desistiu"
    )
    confirmadas = por_status.get("confirmada", 0) + por_status.get("realizada", 0)
    pendentes = por_status.get("pendente", 0)

    motivos_aceite = Counter()
    for v in visitas:
        if v.resultado in ("matriculado", "reserva") and (v.motivo_aceite or "").strip():
            motivos_aceite[v.motivo_aceite.strip()[:80]] += 1

    motivos_recusa = Counter()
    for v in visitas:
        if v.status == "recusada" or v.resultado == "desistiu":
            txt = (v.motivo_desistencia or "").strip()
            if txt:
                motivos_recusa[txt[:80]] += 1
            elif v.status == "recusada":
                motivos_recusa["Recusada pela escola (sem motivo)"] += 1

    pontos = Counter()
    for v in visitas:
        txt = (v.pontos_melhoria or "").strip()
        if txt:
            # Quebra por linha ou ponto-e-vírgula
            for parte in txt.replace(";", "\n").splitlines():
                p = parte.strip()
                if p:
                    pontos[p[:100]] += 1

    # Desempenho por funcionário (membros que atenderam)
    desempenho: dict[str, dict] = {}
    for v in visitas:
        nomes = [m.nome for m in v.membros_lista]
        if not nomes:
            continue
        for nome in nomes:
            d = desempenho.setdefault(
                nome,
                {
                    "nome": nome,
                    "visitas": 0,
                    "presentes": 0,
                    "matriculas": 0,
                    "reservas": 0,
                    "desistencias": 0,
                },
            )
            d["visitas"] += 1
            if (v.presente or "") == "ok":
                d["presentes"] += 1
            if v.resultado == "matriculado":
                d["matriculas"] += 1
            elif v.resultado == "reserva":
                d["reservas"] += 1
            elif v.resultado == "desistiu":
                d["desistencias"] += 1

    for d in desempenho.values():
        base = d["visitas"] or 1
        d["taxa_conversao"] = round(
            100.0 * (d["matriculas"] + d["reservas"]) / base, 1
        )
        d["taxa_presenca"] = round(100.0 * d["presentes"] / base, 1)

    desempenho_lista = sorted(
        desempenho.values(), key=lambda x: (-x["taxa_conversao"], -x["visitas"])
    )

    taxa_aceite = round(100.0 * aceites / total, 1) if total else 0.0
    taxa_comparecimento = (
        round(100.0 * presentes / (presentes + ausentes), 1)
        if (presentes + ausentes)
        else 0.0
    )
    taxa_confirmacao = (
        round(100.0 * confirmadas / total, 1) if total else 0.0
    )

    top_series = por_serie.most_common(8)
    top_motivos_aceite = motivos_aceite.most_common(8)
    top_motivos_recusa = motivos_recusa.most_common(8)
    top_pontos = pontos.most_common(10)

    analise = gerar_analise_swot(
        total=total,
        taxa_aceite=taxa_aceite,
        taxa_comparecimento=taxa_comparecimento,
        taxa_confirmacao=taxa_confirmacao,
        pendentes=pendentes,
        recusas=recusas,
        top_series=top_series,
        top_motivos_aceite=top_motivos_aceite,
        top_motivos_recusa=top_motivos_recusa,
        top_pontos=top_pontos,
        desempenho=desempenho_lista,
    )

    return {
        "total": total,
        "por_status": dict(por_status),
        "por_serie_labels": [x[0] for x in top_series],
        "por_serie_valores": [x[1] for x in top_series],
        "por_resultado_labels": [x[0] for x in por_resultado.most_common()],
        "por_resultado_valores": [x[1] for x in por_resultado.most_common()],
        "motivos_aceite_labels": [x[0] for x in top_motivos_aceite],
        "motivos_aceite_valores": [x[1] for x in top_motivos_aceite],
        "motivos_recusa_labels": [x[0] for x in top_motivos_recusa],
        "motivos_recusa_valores": [x[1] for x in top_motivos_recusa],
        "pontos_labels": [x[0] for x in top_pontos],
        "pontos_valores": [x[1] for x in top_pontos],
        "presentes": presentes,
        "ausentes": ausentes,
        "aceites": aceites,
        "recusas": recusas,
        "taxa_aceite": taxa_aceite,
        "taxa_comparecimento": taxa_comparecimento,
        "taxa_confirmacao": taxa_confirmacao,
        "desempenho": desempenho_lista,
        "analise": analise,
        "status_labels": [dict(STATUS_VISITA).get(k, k) for k in por_status],
        "status_valores": list(por_status.values()),
    }


def gerar_analise_swot(
    *,
    total: int,
    taxa_aceite: float,
    taxa_comparecimento: float,
    taxa_confirmacao: float,
    pendentes: int,
    recusas: int,
    top_series: list,
    top_motivos_aceite: list,
    top_motivos_recusa: list,
    top_pontos: list,
    desempenho: list,
) -> str:
    if total == 0:
        return (
            "Não há visitas no período selecionado. Amplie o intervalo de datas "
            "ou confirme se há solicitações registradas para gerar a análise SWOT "
            "e os indicadores."
        )

    fortes = []
    fracos = []
    oportunidades = []
    ameacas = []

    if taxa_aceite >= 40:
        fortes.append(
            f"Boa taxa de conversão em matrícula/reserva ({taxa_aceite}% das visitas do período)."
        )
    elif taxa_aceite >= 20:
        fortes.append(
            f"Conversão moderada ({taxa_aceite}%) — há base para melhorar o fechamento após a visita."
        )
    else:
        fracos.append(
            f"Taxa de aceite baixa ({taxa_aceite}%). Revisar argumento comercial e acompanhamento pós-visita."
        )

    if taxa_comparecimento >= 80:
        fortes.append(
            f"Alto comparecimento às visitas agendadas ({taxa_comparecimento}%)."
        )
    elif taxa_comparecimento > 0 and taxa_comparecimento < 60:
        fracos.append(
            f"Comparecimento aquém do ideal ({taxa_comparecimento}%). Reforçar lembretes e confirmação no dia anterior."
        )

    if taxa_confirmacao >= 70:
        fortes.append(
            f"Equipe responde bem às solicitações (confirmação em {taxa_confirmacao}% dos casos)."
        )
    elif pendentes > total * 0.3:
        fracos.append(
            f"Há {pendentes} visitas pendentes no período — risco de atraso no atendimento às famílias."
        )

    if top_series:
        serie, qtd = top_series[0]
        fortes.append(f"Classe mais procurada: {serie} ({qtd} solicitações).")
        if len(top_series) >= 2:
            oportunidades.append(
                f"Diversificar comunicação também para {top_series[1][0]} "
                f"({top_series[1][1]} pedidos), segunda série mais buscada."
            )

    if top_motivos_aceite:
        oportunidades.append(
            "Motivos de aceite mais citados: "
            + "; ".join(f"{m} ({n})" for m, n in top_motivos_aceite[:3])
            + ". Usar esses argumentos no material de divulgação."
        )

    if top_motivos_recusa:
        ameacas.append(
            "Principais motivos de recusa/desistência: "
            + "; ".join(f"{m} ({n})" for m, n in top_motivos_recusa[:3])
            + "."
        )
        fracos.append(
            "Tratar os motivos de recusa mais frequentes como prioridade de melhoria no atendimento."
        )

    if top_pontos:
        oportunidades.append(
            "Pontos a melhorar registrados pela equipe: "
            + "; ".join(f"{m} ({n})" for m, n in top_pontos[:4])
            + "."
        )

    if desempenho:
        melhor = desempenho[0]
        fortes.append(
            f"Destaque de atendimento: {melhor['nome']} "
            f"({melhor['visitas']} visitas, {melhor['taxa_conversao']}% de conversão)."
        )
        if len(desempenho) > 1:
            menor = desempenho[-1]
            if menor["taxa_conversao"] < melhor["taxa_conversao"] - 15:
                oportunidades.append(
                    f"Alinhar práticas de {menor['nome']} com o que funciona bem "
                    f"com {melhor['nome']} (gap de conversão)."
                )

    if recusas:
        ameacas.append(
            f"{recusas} casos de recusa/desistência no período — acompanhar tendência mês a mês."
        )

    linhas = [
        "ANÁLISE GERAL DAS VISITAS (SWOT)",
        "",
        "PONTOS FORTES (Strengths)",
        *[f"• {x}" for x in (fortes or ["Ainda sem pontos fortes claros no período — volume baixo de resultados preenchidos."])],
        "",
        "PONTOS FRACOS (Weaknesses)",
        *[f"• {x}" for x in (fracos or ["Nenhum ponto fraco crítico evidenciado pelos indicadores atuais."])],
        "",
        "OPORTUNIDADES (Opportunities)",
        *[f"• {x}" for x in (oportunidades or ["Ampliar o preenchimento do resultado após cada visita para enriquecer a análise."])],
        "",
        "AMEAÇAS / RISCOS (Threats)",
        *[f"• {x}" for x in (ameacas or ["Sem ameaças relevantes detectadas no período."])],
        "",
        "DESEMPENHO DA EQUIPE",
    ]
    if desempenho:
        for d in desempenho:
            linhas.append(
                f"• {d['nome']}: {d['visitas']} visitas | "
                f"presença {d['taxa_presenca']}% | "
                f"conversão {d['taxa_conversao']}% "
                f"(matrículas {d['matriculas']}, reservas {d['reservas']}, "
                f"desistências {d['desistencias']})"
            )
    else:
        linhas.append(
            "• Sem funcionários vinculados às visitas do período "
            "(confirme a equipe ao aceitar a solicitação)."
        )

    linhas.extend(
        [
            "",
            "RECOMENDAÇÃO",
            "• Preencher o resultado de cada visita realizada (presente, aceite/recusa e pontos de melhoria) "
            "para que os indicadores e esta análise fiquem cada vez mais precisos.",
        ]
    )
    return "\n".join(linhas)


def exportar_visitas_excel(visitas: list[Visita]) -> BytesIO:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as exc:
        raise RuntimeError(
            "Pacote openpyxl não instalado. No terminal do projeto rode: "
            "pip install openpyxl"
        ) from exc

    wb = Workbook()
    ws = wb.active
    ws.title = "Visitas"

    headers = [
        "Protocolo",
        "Data visita",
        "Hora",
        "Status",
        "Criança",
        "Mãe",
        "Pai",
        "Telefone",
        "Série pretendida",
        "Período",
        "Ano pretendido",
        "Unidade",
        "Nascimento",
        "Idade",
        "Origem contato",
        "Quem recebe",
        "Presente",
        "Resultado",
        "Data reserva",
        "Posição",
        "Motivo aceite",
        "Motivo desistência/recusa",
        "Pontos a melhorar",
        "Observação",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for v in visitas:
        ws.append(
            [
                v.protocolo,
                v.data.isoformat() if v.data else "",
                v.hora.strftime("%H:%M") if v.hora else "",
                v.status_rotulo,
                v.nome_aluno or "",
                v.nome_mae or "",
                v.nome_pai or "",
                v.telefone_contato
                or (v.responsavel.telefone if v.responsavel else "")
                or "",
                v.serie_rotulo if v.serie_rotulo != "—" else "",
                v.periodo_rotulo if v.periodo_rotulo != "—" else "",
                v.ano_pretendido or "",
                v.unidade_rotulo if v.unidade_rotulo != "—" else "",
                v.data_nascimento.isoformat() if v.data_nascimento else "",
                v.idade_aluno or "",
                v.origem_rotulo if v.origem_rotulo != "—" else "",
                v.membros_nomes if v.membros_nomes != "—" else "",
                v.presente_rotulo,
                v.resultado_rotulo if v.resultado_rotulo != "—" else "",
                v.data_reserva.isoformat() if v.data_reserva else "",
                v.posicao or "",
                v.motivo_aceite or "",
                v.motivo_desistencia or "",
                v.pontos_melhoria or "",
                v.observacao or "",
            ]
        )

    bio = BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio
