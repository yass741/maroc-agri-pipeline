FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir ".[gcp]"
# Exemple : docker run --env-file .env agri-pipeline ingest barrages
ENTRYPOINT ["agri"]
