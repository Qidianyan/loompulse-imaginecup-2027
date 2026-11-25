FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOOMPULSE_HOST=0.0.0.0 \
    LOOMPULSE_PORT=8088

COPY app/ /app/app/

EXPOSE 8088
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8088/api/v1/health')" || exit 1

CMD ["python3", "-m", "app.server"]
