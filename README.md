# VISORA — Sistema Inteligente de Gestão de Estacionamentos

Sistema web para gestão operacional e financeira de estacionamentos, integrado a um módulo de visão computacional para reconhecimento automático de placas veiculares.

A aplicação permite centralizar o gerenciamento de estacionamentos, clientes, veículos, movimentações e informações financeiras, utilizando reconhecimento automatizado de placas nos padrões brasileiros antigo e Mercosul.

## Arquitetura do Projeto

O projeto está organizado em módulos independentes, com responsabilidades bem definidas:

| Diretório | Descrição |
|---|---|
| `computer-vision/` | Pipeline de visão computacional para detecção, reconhecimento e validação de placas veiculares. |
| `backend/` | API REST desenvolvida com FastAPI, responsável pelas regras de negócio, persistência e gerenciamento dos dados. |
| `frontend/` | Aplicação web desenvolvida em Angular 17, composta pela área administrativa e pelo portal do cliente. |
| `docs/` | Documentação técnica, arquitetura do sistema, modelo de dados e instruções de implantação. |

## Requisitos

Antes de iniciar, certifique-se de possuir os seguintes componentes instalados:

- Python 3.11 ou superior.
- Node.js 20 ou superior.
- PostgreSQL 15 ou superior, caso não utilize Docker.
- Docker e Docker Compose, para execução conteinerizada.

## Instalação e Execução Local

#### 1. Backend e Visão Computacional

Na raiz do projeto, crie e ative um ambiente virtual Python:

```bash
python -m venv .venv
```

Linux / macOS:

```bash
source .venv/bin/activate
```

Windows:

```bash
.venv\Scripts\activate
```

Instale as dependências do backend e do módulo de visão computacional:

```bash
pip install -r backend/requirements.txt
pip install -e computer-vision/
```

Configure as variáveis de ambiente necessárias para a conexão com o banco de dados e demais serviços.

Em seguida, execute as migrações e a carga inicial de dados:

```bash
cd backend

alembic upgrade head
python -m app.seed
```

Inicie a API:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 2. Frontend

Em outro terminal, acesse o diretório do frontend:

```bash
cd frontend
```

Instale as dependências:

```bash
npm install
```

Inicie a aplicação:

```bash
npm start
```

O frontend estará disponível em:

```text
http://localhost:4200
```



## Documentação

A documentação técnica complementar está disponível no diretório `docs/`, incluindo informações sobre arquitetura, estrutura de dados e implantação do sistema.
