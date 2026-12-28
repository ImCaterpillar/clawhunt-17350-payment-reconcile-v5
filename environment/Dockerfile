# python:3.12.16-slim-trixie, Linux ARM64 v8 image manifest.
FROM python@sha256:94f81d83e0b4004eac3b36d9895112740bd9d5524a2981fe6fb7b3e4324f7170
LABEL org.opencontainers.image.title="clawhunt-17350-payment-batch-reconcile"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /task
COPY starter/ /task/environment/starter/
RUN set -eu; mkdir -p /task/solution /task/reference; \
    python3 /task/environment/starter/fixtures.py /task/reference/case.json; \
    printf '%s\n' '#!/bin/sh' 'set -eu' 'exec python3 /task/environment/starter/main.py "$@"' >/task/solution/solve.sh; \
    chmod 755 /task/solution/solve.sh
CMD ["sleep", "infinity"]
