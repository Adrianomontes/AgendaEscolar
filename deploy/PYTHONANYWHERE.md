# Deploy no PythonAnywhere — Agenda Escolar (2º Web App)

## Endereço público (padrão PythonAnywhere)

Enquanto não houver domínio próprio:

```
https://AdrianoJesusMontes130472.pythonanywhere.com
```

Se o PetAgenda **já** usar esse endereço, o Agenda Escolar precisará de um dos seguintes:

1. **Outro usuário / outro plano** com 2º web app, ou  
2. Um **domínio/subdomínio** apontando para o 2º Web App (ex.: `visitas.seudominio.com.br`), ou  
3. No plano que permite **múltiplos web apps**, cada um tem sua própria URL  
   (ex.: `AdrianoJesusMontes130472.pythonanywhere.com` vs outro hostname configurado).

Na prática: na aba **Web**, cada Web App lista a URL dele no topo. Use a URL do app **AgendaEscolar**.

---

## 1. Clonar o projeto (Bash do PythonAnywhere)

```bash
cd /home/AdrianoJesusMontes130472
git clone https://github.com/Adrianomontes/AgendaEscolar.git
cd AgendaEscolar
python3.10 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edite o `.env` (mínimo):

```bash
nano .env
```

```
SECRET_KEY=uma-chave-longa-e-aleatoria
DATABASE_URL=sqlite:////home/AdrianoJesusMontes130472/AgendaEscolar/agenda_escolar.db
APP_NOME=Agenda Escolar
APP_BASE_URL=https://SUA-URL-DO-WEBAPP.pythonanywhere.com
SLA_MINUTOS=30
```

(Troque `SUA-URL-DO-WEBAPP` pela URL real que a aba Web mostrar.)

---

## 2. Criar o 2º Web App

1. Aba **Web** → **Add a new web app**  
2. Escolha **Manual configuration** (não Django/Flask wizard se preferir controle total)  
3. Python **3.10** (ou a mesma versão do venv)  
4. Em **Source code** / **Working directory**:

```
/home/AdrianoJesusMontes130472/AgendaEscolar
```

5. **Virtualenv**:

```
/home/AdrianoJesusMontes130472/AgendaEscolar/.venv
```

6. Abra o arquivo **WSGI** e substitua o conteúdo por:

```python
import os
import sys

project_home = "/home/AdrianoJesusMontes130472/AgendaEscolar"
if project_home not in sys.path:
    sys.path.insert(0, project_home)

os.chdir(project_home)

from wsgi import app as application
```

7. **Reload** o Web App.

---

## 3. Contas demo (primeiro acesso)

| Perfil | E-mail | Senha |
|--------|--------|-------|
| Direção | `admin@escola.local` | `admin123` |
| Pedagógico | `pedagogico@escola.local` | `pedago123` |

**Troque as senhas** assim que validar o ambiente.

---

## 4. Atualizar depois de mudanças

```bash
cd /home/AdrianoJesusMontes130472/AgendaEscolar
git pull origin main
source .venv/bin/activate
pip install -r requirements.txt
```

Aba **Web** → **Reload**.

---

## Observação sobre plano

O plano gratuito do PythonAnywhere costuma permitir **1 web app**. Se não aparecer “Add a new web app”, será preciso upgrade ou outro usuário PA só para o Agenda Escolar.
