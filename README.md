# Agenda Escolar

Sistema **genérico** de agendamento de visitas de pais/responsáveis à escola.

Sem vínculo com agendaspet, pet shops ou qualquer instituição específica.  
Pode ser proposto a qualquer escola; a identidade visual/domínio entram depois, formalmente.

## O que já faz (MVP)

| Público | Função |
|---------|--------|
| **Responsáveis** | Cadastro, login, solicitar visita (data/hora/segmento), acompanhar e cancelar |
| **Equipe escolar** | Painel com solicitações pendentes, confirmar/recusar |
| **Coordenação pedagógica** | Filtra visitas pela faixa etária configurada no usuário |
| **Agenda** | Grade semanal com vagas por horário (seed demo seg–sex) |

## Como rodar (local)

```bash
cd AgendaEscolar
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux / PythonAnywhere
source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # ou: cp .env.example .env
python run.py
```

Abra: http://127.0.0.1:5001

### Contas demo (criadas no 1º start)

| Perfil | E-mail | Senha |
|--------|--------|-------|
| Direção / admin | `admin@escola.local` | `admin123` |
| Coord. pedagógica (Infantil) | `pedagogico@escola.local` | `pedago123` |

Responsáveis: use **Sou responsável** na home.

## Papéis previstos (modelo)

- Direção  
- Coordenação pedagógica (com faixas: Infantil, Anos iniciais/finais, Médio…)  
- Coordenação administrativa  
- Financeiro  
- Secretaria  

## Próximos passos (quando houver proposta formal)

1. Branding e domínio da escola contratante  
2. Botão “Agendar visita” no site institucional apontando para este app  
3. WhatsApp de confirmação (opcional)  
4. Multi-escola (SaaS) se for produto comercial  
5. 2º Web App no PythonAnywhere (projeto separado do PetAgenda) — ver `deploy/PYTHONANYWHERE.md`

## Estrutura

```
AgendaEscolar/
  app/           # Flask (auth, publico, painel)
  config.py
  run.py
  requirements.txt
```
