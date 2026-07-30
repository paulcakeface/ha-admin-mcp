FROM python:3.13.5-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --gid 10001 haadmin \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin haadmin

WORKDIR /srv/ha-admin-mcp

COPY requirements.txt .
RUN pip install --no-cache-dir --requirement requirements.txt

COPY app ./app

USER 10001:10001
EXPOSE 8000

CMD ["python", "-m", "app.server"]
