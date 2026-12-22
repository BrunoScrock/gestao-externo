# Build context: raiz do repositório Gestao-externo
# gcloud builds submit --tag ... .
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY external_app/requirements.txt /app/external_app/requirements.txt
RUN pip install --no-cache-dir -r /app/external_app/requirements.txt
COPY external_app/ /app/external_app/
RUN adduser --disabled-password --gecos "" appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 8081
CMD ["gunicorn", "--bind", "0.0.0.0:8081", "--workers", "2", "--timeout", "60", "external_app.app:application"]
