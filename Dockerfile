FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/app/instance
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 10001 --create-home app \
    && install -d -m 700 -o app -g app /app/instance
COPY --chown=app:app app.py survey.py ./
COPY --chown=app:app templates templates
COPY --chown=app:app static static
USER app
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/health',timeout=3)"]
CMD ["gunicorn", "--bind", "0.0.0.0:3000", "--workers", "2", "app:create_app()"]
