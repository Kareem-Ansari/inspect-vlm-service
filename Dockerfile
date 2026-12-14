FROM python:3.12-slim

# HF_HOME: where the model is cached. DB_PATH: where the request log goes.
# Both point at /tmp because the container runs as a non-root user, and /tmp is always writable.
ENV HF_HOME=/tmp/hf \
    DB_PATH=/tmp/requests.db \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so Docker reuses this layer when only the code changes.
# The CPU-only PyTorch wheel keeps the image far smaller than the default GPU one.
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN useradd --create-home appuser
USER appuser

EXPOSE 7860
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
