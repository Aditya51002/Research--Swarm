FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as an unprivileged user; the app writes nothing to disk.
RUN useradd --system --no-create-home --uid 10001 app
USER app

EXPOSE 8000

# 64 KB is plenty for the one small auth message a client sends; it also caps pre-login frames.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--ws-max-size", "65536"]
