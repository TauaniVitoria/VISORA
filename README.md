# VISORA - Sistema de Gestao de Estacionamentos com ALPR

Aplicacao web multi-tenant para gestao operacional e financeira de estacionamentos com reconhecimento automatico de placas veiculares (ALPR) nos padroes brasileiro antigo e Mercosul.

## Estrutura do Projeto

- `computer-vision/`: Pipeline ALPR (YOLOv8, CLAHE, CRNN/EasyOCR, validacao regulamentar e rastreamento temporal).
- `backend/`: API REST em FastAPI, SQLAlchemy 2.0, Alembic e PostgreSQL.
- `frontend/`: Interface web em Angular 17 (Area Administrativa e Portal do Cliente).
- `docs/`: Documentacao tecnica de arquitetura, modelo de dados e implantacao.

## Requisitos

- Python 3.11+
- Node.js 20+
- PostgreSQL 15+ (ou Docker / Docker Compose)

## Execucao com Docker

```bash
docker compose up -d --build
```

- Frontend: `http://localhost:4200`
- Backend API / Swagger: `http://localhost:8000/docs`

## Execucao Local

### 1. Backend e Visao Computacional

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
pip install -e computer-vision/

cd backend
alembic upgrade head
python -m app.seed
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 2. Frontend

```bash
cd frontend
npm install
npm start
```

## Testes Automatizados

### Backend e Visao Computacional (Pytest)

```bash
.venv/bin/pytest
```

### Frontend (Karma / Jasmine)

```bash
cd frontend
npx ng test --watch=false --browsers=ChromeHeadless
```
