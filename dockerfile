FROM python:3.13-slim

WORKDIR /app

COPY pyproject.toml README.MD ./
COPY tapo-term.py tapo_term.py

RUN pip install --no-cache-dir ".[web]"

EXPOSE 8000

ENV TAPO_USERNAME="" \
    TAPO_PASSWORD="" \
    TAPO_LOG=""

CMD ["tapo-term", "--serve"]