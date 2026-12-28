FROM python:3.11-slim@sha256:a3ab0b966bc4e91546a033e22093cb840908979487a9fc0e6e38295747e49ac0

LABEL org.opencontainers.image.source="https://github.com/POWERFULMOVES/PMOVES.AI"
LABEL org.opencontainers.image.description="Chat Relay - NATS to Supabase Realtime bridge"

WORKDIR /app

# Install dependencies
COPY services/chat-relay/requirements.txt services/chat-relay/requirements.lock ./
RUN pip install --no-cache-dir --constraint requirements.lock -r requirements.txt

# Copy source
COPY services/chat-relay/main.py services/chat-relay/redaction.py .

# Non-root user
RUN useradd -m -u 1000 pmoves
USER pmoves

# Health check using Python (curl not available in slim image)
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8102/healthz', timeout=5)" || exit 1

EXPOSE 8102

CMD ["python", "main.py"]
