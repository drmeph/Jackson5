# Build a tiny FastAPI greeting service from scratch

Bootstrap a brand-new Python service in this (essentially empty) repo. By the
end of the cycle, the repo should be a runnable, tested, CI-protected service.

## What to build

- A FastAPI app exposing `GET /` that returns the JSON body
  `{"message": "Hello, world!"}` with status 200.
- The ASGI entrypoint must be `app.main:app` so it can be served with
  `uvicorn app.main:app --reload`.

## Project shape

- Python ≥ 3.11.
- **Packaging**: `pyproject.toml` (PEP 621). No `setup.py`, no `requirements.txt`.
- **Runtime deps**: `fastapi`, `uvicorn[standard]`.
- **Dev deps**: `pytest`, `httpx` (needed by FastAPI's `TestClient`).
- **Layout**:
  ```
  app/
    __init__.py
    main.py
  tests/
    blackbox/
    unit/
  pyproject.toml
  README.md
  .github/workflows/ci.yaml
  ```

## Tests required

- **Black-box** (`tests/blackbox/test_root.py`): use `fastapi.testclient.TestClient`
  to hit `GET /` and assert the status code + JSON body.
- **Unit** (`tests/unit/test_main.py`): assert that `app.main.app` is a FastAPI
  instance and that the registered route `/` exists.

## CI required

- `.github/workflows/ci.yaml` triggered on `push` and `pull_request`.
- Job: install deps via `pip install -e .[dev]`, then run `pytest`.
- Use `actions/setup-python@v5` pinned to Python 3.11.

## README required

Include three sections: **Install**, **Run**, **Test** — each with concrete
copy-pasteable commands.

## Constraints

- The repo may already contain a `README.md` from `gh repo create --add-readme`.
  Replace its contents, don't preserve them.
- Do not add a Dockerfile, database, auth, or logging config — out of scope.
- Do not add additional endpoints beyond `GET /` — out of scope for this cycle.
- Keep all generated code minimal; this is a starter, not a template
  framework.

## Out of scope (explicit)

- A `/healthz` endpoint (covered by `specs/example-feature.md` as the
  follow-up cycle).
- Multiple environments, deployment targets, container builds, observability.
