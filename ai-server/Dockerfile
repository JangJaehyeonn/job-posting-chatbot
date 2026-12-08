FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY app ./app
COPY fixtures ./fixtures
COPY knowledge ./knowledge
RUN pip install --no-cache-dir ".[langfuse]"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
