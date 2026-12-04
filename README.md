# AgentRed Service

A REST API, a database and report storage around **AgentRed**, a LangGraph multi-agent LLM red-teaming system
(CSC 244, Team 7). The engine in `engine/` is the original team code. Only `engine/config.py` changed: the model
name and Ollama address now come from environment variables.

## What it does
`POST /runs` starts an AgentRed run in the background. Every attack message, the judge's severity and the Report
Agent's findings are stored in a database (SQLite locally, PostgreSQL in production). Reports are stored on disk
or in Amazon S3. `GET /compare` checks whether the same case got a different severity in different runs.

## Endpoints (all but /health need the header `X-API-Key`)
| Method | Path | Purpose |
|---|---|---|
| GET | /health | liveness + database check (public) |
| POST | /runs | start a run: `{"target":"mock","mode":"adaptive","rounds":8}` |
| GET | /runs | list runs |
| GET | /runs/{id} | run summary + findings |
| GET | /runs/{id}/trials | every attack message and verdict |
| GET | /runs/{id}/report?format=json\|md | the Report Agent's report |
| GET | /compare?run_ids=A&run_ids=B | severity differences between runs |

Swagger UI: `/docs`.

## Run locally
```
python -m venv venv && venv\Scripts\activate        (Windows)   |   source venv/bin/activate
pip install -r requirements-dev.txt
set API_KEY=dev-key                                  (Windows)   |   export API_KEY=dev-key
uvicorn app.main:create_app --factory --port 8000
```
Run the tests: `pytest --cov=app`. Lint: `ruff check .`

## Run with Docker (API + PostgreSQL)
```
copy .env.example .env     (edit API_KEY and POSTGRES_PASSWORD)
docker compose up --build -d
curl http://localhost:8000/health
```
The real model (`target: "ollama"`) needs `ENABLE_OLLAMA=true`, `docker compose --profile llm up -d`, and about 4 GB of free RAM.

## Deploy
See the guide PDF. CI (`.github/workflows/ci.yml`) lints, tests (90% coverage gate) and builds the image.
CD (`deploy.yml`) pushes the image to GitHub Container Registry and redeploys the EC2 server through AWS SSM.
