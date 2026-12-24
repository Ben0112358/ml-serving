# ml-serving

`ml-serving` is the model serving stage of the ML pipeline. Its purpose is to take trained ML models from `ml-training` and expose them on endpoints.  

This submodule forms a self-contained step in the larger ML pipeline:

```
ml-infra → ml-data → ml-training → ml-serving → ml-ui
```

`ml-serving` can be run **locally** for development or as part of the **full pipeline** orchestrated via `execute.sh` from https://github.com/Ben0112358/ml-pipeline.

To get an overview of how all sub-repos in the full pipeline are tied together, refer to https://github.com/Ben0112358/ml-meta. Links to all sub-repos can be found therein as well.

---

## Project Structure

```
ml-serving/
├── docker-compose.<project_name>.yaml  # Docker Compose file per project
├── Dockerfile.<project_name>           # Dockerfile per project
├── LICENSE
├── poetry.lock
├── pyproject.toml
├── README.md
├── src/
│   └── ml_serving/
│       ├── config.py                   # Global configuration (paths, suffixes)
│       ├── dummy_project/              # Minimal example project
│       │   ├── serving.py              # Core serving logic (API endpoints)
│       │   ├── __main__.py             # Local dev CLI entrypoint
│       │   └── __init__.py
│       ├── board_meeting_protocol/     # Board meeting protocol project
│       ├── investing_allocation_optimizer/  # Investing allocation optimizer project
│       └── utils/                      # Shared utils (logging)
└── tests/                              # Unit tests, mirroring src/ml_serving/
```

---

## Prerequisites

- **OS**: Linux or macOS  
- **Docker**: Installed and running  
- **Python**: 3.13 (`>=3.13,<3.14`); use `poetry sync`  
- **Poetry**: For dependency management  

Set the base directory where shared ML assets and configs are stored:

```bash
export ML_HOMELAB_ROOT=/absolute/path/to/ml-homelab
```

Also set network and port for containerized serving:

```bash
export DOCKER_NETWORK_NAME=<network_name>
export SERVING_PORT=<port_number>
```

Every image build copies in a local `ml-training` checkout, so also set the directory that contains it (the parent of the `ml-training` checkout):

```bash
export ML_WORKSPACE_ROOT=/absolute/path/to/workspace_root
```

---

## Containerized run (more control)

`ml-serving` can be run for example in the following way. You may add args as you see fit.

```bash
export ML_HOMELAB_ROOT=/path/to/ml_homelab_root
export DOCKER_NETWORK_NAME=<network_name>
export SERVING_PORT=<port_number>
export ML_WORKSPACE_ROOT=/path/to/workspace_root
docker-compose -f docker-compose.<project_name>.yaml -p "<project_name>_<mode>" build --no-cache
docker-compose -f docker-compose.<project_name>.yaml -p "<project_name>_<mode>" up
```

For more control, the following can be exported:

```bash
export MODEL_DIR=/path/to/models
export LOGS_DIR=/path/to/logs
export OUTPUT_SUFFIX=some_suffix
```

**Notes**:
- The serving container exposes the API on `localhost:$SERVING_PORT`.  
- Relative `MODEL_DIR` and `LOGS_DIR` values (default `models` and `logs/serving`) resolve under `ML_HOMELAB_ROOT`, which is the directory mounted into the container. When `CONFIG_PATH` points to an existing YAML file with `paths.models` or `paths.data_logs`, those values override `MODEL_DIR` and `LOGS_DIR`; missing or empty entries fall back to the environment variables.
- The image will have name `${PROJECT_NAME:-<project_name>}_${MODE:-local}_serving:latest`. If this is not what you want, you need to export `PROJECT_NAME` and `MODE` to suit your needs.
- The image installs `ml-training` from `$ML_WORKSPACE_ROOT/ml-training` at build time. A dev pipeline run uses the copied local checkout. A prod run uses the cloned GitHub `main`. A direct compose build needs `ML_WORKSPACE_ROOT` set to the parent of the checkouts.

---

## Python run (less control; simplified)

Run `ml-serving` locally with sensible defaults:

```bash
export ML_HOMELAB_ROOT=/path/to/ml_homelab_root
export DOCKER_NETWORK_NAME=<network_name>
export SERVING_PORT=<port_number>
export ML_WORKSPACE_ROOT=/path/to/workspace_root
python -m ml_serving.<project_name>
```

Or with more control over directories and outputs:

```bash
export ML_HOMELAB_ROOT=/path/to/ml_homelab_root
export DOCKER_NETWORK_NAME=<network_name>
export SERVING_PORT=<port_number>
export ML_WORKSPACE_ROOT=/path/to/workspace_root
export MODEL_DIR=/path/to/models
export LOGS_DIR=/path/to/logs
export OUTPUT_SUFFIX=some_suffix

python -m ml_serving.<project_name>
```
Also here, the serving container exposes the API on `localhost:$SERVING_PORT`.  
`python -m ml_serving.<project_name>` runs `docker compose -f docker-compose.<project_name>.yaml up --build` (with `-d` for `investing_allocation_optimizer`), so run it from the repository root and with `ML_WORKSPACE_ROOT` set as above.

---

## Adding a New Project
1. Create a folder under `ml_serving/` with your project name:

```
src/ml_serving/<new_project>/
```

2. Implement the modules (mirroring `dummy_project`):

- `serving.py` → core serving logic (API endpoints)  
- `__main__.py` → optional CLI entrypoint for local dev  
- `__init__.py` → marks the package  

3. Add corresponding `docker-compose.<new_project>.yaml` and `Dockerfile.<new_project>`.

4. Set project-specific configuration in `ml_serving/config.py` or via environment variables (`MODEL_DIR`, `LOGS_DIR`, `OUTPUT_SUFFIX`, `DOCKER_NETWORK_NAME`, `SERVING_PORT`).  

`src/ml_serving/dummy_project` is a very simple project which can be studied to learn how it all ties together.

---

## board_meeting_protocol

Text is extracted from `.docx`, `.pdf`, and `.odt`. Writing returns a new file of the same type as the new input. When a finished protocol is available, that file's font, font style, and margins are applied. Logos and tables are not copied. Reviewing returns short copyable feedback text, as a nested list of edits. Nothing is sent. History rows are optional; a row that is sent needs its first two documents. Optional review feedback is pasted text, not a file. Jobs are asynchronous: `POST /jobs`, then poll or cancel. While a job runs, its trace lists each model call, any thinking text, the reply, and the history-row text sent to the orchestrator.

The default model backend is any OpenAI-compatible chat API. Set `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `OPENAI_MODEL`. A second backend is listed by `GET /options` when `CURSOR_API_KEY` is set. That request can also carry a model id for the history rows and a different model id for the orchestrator.

## investing_allocation_optimizer

Serves a portfolio allocation optimizer trained in `ml-training`. At startup it loads `model_$OUTPUT_SUFFIX.pkl` from `MODEL_DIR`. `GET /options` lists the available metrics, the assets, and the default request values. Optimizations are asynchronous jobs: `POST /jobs` returns a `job_id`, `GET /jobs/{job_id}` polls it, and `DELETE /jobs/{job_id}` cancels it. A job's status is `queued`, `running`, `completed`, `failed`, or `cancelled`; while it runs, the response shows trials done, the best value so far, and the trial history, and the final result is included once it completes. A request can set the metric, the number of trials (1 to 5000, default 100), the horizon in years (default 10), the number of bootstrap paths (default 1000), and optional per-asset weight bounds between 0 and 1; a bound whose `min` is above its `max` is rejected with 400. Up to two jobs run at a time. Jobs are kept in memory only, so they are lost when the service restarts. `POST /predict` runs the same optimization synchronously, with the request fields wrapped in `data`.

## Testing

Run unit tests and lint checks with Poetry:

```bash
poetry run pytest tests/
poetry run black --check .
poetry run flake8 .
```

## CI

Pull requests and pushes to `main` run lint (`black`, `flake8`), tests (`pytest`), and security checks (Gitleaks, Trivy, CodeQL, Bandit, pip-audit). Trivy, Bandit, and pip-audit **fail the workflow only on HIGH/CRITICAL** findings; fix versions are bumped in `pyproject.toml` when advisories require it. Dependabot opens weekly grouped updates for Python and GitHub Actions.
