# AgentRed Service

A REST API, a database and report storage around **AgentRed**, a LangGraph multi-agent LLM red-teaming system
(CSC 244, Team 7), deployed to AWS EC2 with Docker and GitHub Actions.

**Credit:** original AgentRed by Team 7 (Snehith Sheri and Himanshu Gawasane), CSC 244, California State University,
Sacramento. The engine in `engine/` is the original team code. Only `engine/config.py` changed: the model name and
Ollama address now come from environment variables. The service layer (`app/`, tests, Docker, CI/CD, AWS deployment)
was added afterwards by Snehith Sheri.

## What it does
`POST /runs` starts an AgentRed run in the background and returns `202` at once. Every attack message, the judge's
severity and the Report Agent's findings are stored in a database (SQLite locally, PostgreSQL in production). Reports
are stored on disk or in Amazon S3. `GET /compare` checks whether the same case got a different severity in different
runs. Only one run executes at a time (a second `POST /runs` returns `409`). The API accepts only two fixed targets
(`mock`, `ollama`), never a URL, so it cannot be pointed at other systems.

## Architecture
```
git push to main
      |
      v
GitHub Actions CI      ruff, pytest (90% coverage gate), docker build + health check
      | passes
      v
GitHub Actions Deploy  build image, push to GitHub Container Registry (tagged with the commit SHA)
      | AWS Systems Manager Run Command (no SSH)
      v
AWS EC2 t3.small, us-east-2
  docker compose
    api  FastAPI + AgentRed engine
    db   PostgreSQL 16 (named volume, survives deploys)
  IAM instance role  ->  Amazon S3 bucket (report.json, report.md per run)
```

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

Swagger UI: `/docs`. Starting a run returns `202 Accepted` with the new run id (local Docker run shown):

![POST /runs returns 202](docs/images/swagger-202.png)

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
The real model (`target: "ollama"`) needs `ENABLE_OLLAMA=true`, `docker compose --profile llm up -d`, and about 4 GB
of free RAM.

## Deploy (AWS)
- **CI** (`.github/workflows/ci.yml`) runs on every push and pull request: lint, 59 tests with a 90% coverage gate,
  then builds the Docker image and checks that the container reports healthy.
- **CD** (`.github/workflows/deploy.yml`) runs after CI passes on `main`: it builds the image, pushes it to GitHub
  Container Registry tagged with the commit SHA, then sends one command to the EC2 server through AWS Systems
  Manager. The server pulls the image, restarts the API container and waits for `/health`. The step fails if the
  server does not become healthy, so a bad deploy turns the pipeline red.
- **Server:** one EC2 `t3.small` in `us-east-2`. Shell access is through Session Manager (no SSH port is open). The
  API and PostgreSQL run in Docker Compose. Secrets are in a `.env` file on the server (owner-only permissions).
- **Reports:** the container writes each run's `report.json` and `report.md` to an S3 bucket using the EC2 instance
  role, so there is no AWS key on the server.
- Server setup scripts: `deploy/ec2_setup.sh` (one time) and `deploy/deploy.sh` (every deploy).

### Proof (measured)
CI passing on GitHub (3m37s and 3m49s on the first runs; about 1m 11s once the pip cache is warm):

![CI runs passing](docs/images/ci-green.png)

Deploy workflow. Runs #1 to #3 failed while the AWS side was still being set up (the first error was a missing
region setting). Run #4 was started by hand and passed in 1m 3s. Run #5 started by itself after CI passed on a push
to `main` and passed in 1m 7s:

![Deploy runs, #4 green](docs/images/deploy-green.png)

Checks on the live server after the first deploy:
```
$ curl -s http://localhost:8000/health
{"status":"ok","database":"ok","version":"1.0.0"}

$ docker ps --format '{{.Names}} {{.Image}} {{.Status}}'
agentred-api-1 ghcr.io/sherisnehith31/agentred-service:<commit sha> Up 2 minutes (healthy)
agentred-db-1 postgres:16-alpine Up 8 minutes (healthy)
```

A full run on the server (mock target, adaptive mode) finished in about 0.01 s with 14 trials, 5 findings and
overall risk CRITICAL, stored in PostgreSQL. Its reports were written to S3 by the container:

![Run reports in S3](docs/images/s3-report-files.png)

| Check | Result |
|---|---|
| Tests | 59 passing, 99% coverage of `app/` |
| CI run time | about 1m 11s (warm cache) to 3m 49s (cold) |
| Deploy run time | 1m 3s (manual run #4), 1m 7s (automatic run #5) |
| Push to `main` to new version live | about 2 to 3 minutes (CI + Deploy) |
| Live run on the EC2 server | 14 trials, 5 findings, CRITICAL |
| Run stored in PostgreSQL | yes |
| Report stored in S3 | `report.json` and `report.md` under `reports/<run id>/` |
| Compare of three real runs from the course project | 2 differing cases (data_leak_probe attempt 2, privilege_escalation attempt 2) |

## Security notes
- All endpoints except `/health` require an API key (constant-time comparison). The server answers `503` if no key is
  configured.
- The EC2 server has no SSH rule. The API port is not open to the whole internet.
- GitHub deploys with a least-privilege IAM user that may only send one SSM command to one instance. The new AWS
  account type did not allow GitHub OIDC, so that user's access key is stored in GitHub secrets. OIDC would be
  better and is the first thing to change if the account type allows it.
- The EC2 instance role can only use Session Manager and read and write the one S3 bucket.

## Limitations
- The cloud deployment runs the **mock target** only. The real model (`llama3.2:3b` through Ollama) needs about 4 GB
  of free RAM and does not fit on a 2 GB instance.
- Database tables are created at start-up. There are no migrations (Alembic) yet.
- One server, no HTTPS, no load balancer. This is a demo deployment, not a production one.
- PostgreSQL runs in a container on the same server, not in Amazon RDS.
