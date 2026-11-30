FROM python:3.14-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends build-essential

COPY --from=ghcr.io/astral-sh/uv:0.11.29 /uv /uvx /bin/

WORKDIR /code

COPY pyproject.toml /code/pyproject.toml

COPY uv.lock /code/uv.lock

RUN uv sync --locked --no-dev --no-install-project

FROM python:3.14-slim

WORKDIR /code

ENV HF_HOME=/code/.hf-cache

COPY --from=builder /code/.venv /code/.venv

ENV PATH="/code/.venv/bin:$PATH"

RUN useradd --create-home appuser

RUN mkdir /code/data && chown appuser /code/data

RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

ENV CACHE_PATH=/code/data/questioncache.json

ENV HF_HUB_OFFLINE=1

COPY vectorstore.json /code

COPY query.py config.py generation.py queryLogFormatter.py questioncache.py vectorstore.py fileoperations.py embedder.py /code/

USER appuser

CMD ["fastapi", "run", "query.py", "--port", "8000"]