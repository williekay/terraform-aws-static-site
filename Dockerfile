# syntax=docker/dockerfile:1
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY terraform ./terraform
RUN useradd --create-home app && mkdir -p /app/data && chown -R app /app
RUN chmod -R a+rX /app
USER app
EXPOSE 8004
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8004/health', timeout=2)"
CMD ["python", "-m", "terraform_aws_static_site", "serve", "--host", "0.0.0.0", "--port", "8004"]
