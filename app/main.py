"""FastAPI routes for the inspection service."""
import io
import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from PIL import Image, UnidentifiedImageError
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import db, limits, logging_setup, model
from app.metrics import ASK_LATENCY, ASK_REQUESTS

log = logging.getLogger("inspect")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging_setup.setup()
    db.init()
    # Load the model in the background (once, never per request). The server
    # answers /health right away and /ready turns 200 when the model is in memory.
    threading.Thread(target=model.load, daemon=True).start()
    yield


app = FastAPI(title="Inspection VLM service", lifespan=lifespan)


def load_image(data: bytes) -> Image.Image:
    """Turn uploaded bytes into an RGB image, or raise ValueError if they aren't a usable image."""
    try:
        img = Image.open(io.BytesIO(data))  # reads only the header, so the size check below is cheap
        if img.width * img.height > limits.MAX_IMAGE_PIXELS:
            raise ValueError("image too large")
        return img.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as err:
        raise ValueError("not an image") from err


def reject(status_code, detail, label, headers=None):
    ASK_REQUESTS.labels(status=label).inc()
    raise HTTPException(status_code=status_code, detail=detail, headers=headers)


@app.get("/", include_in_schema=False)
def root():
    """Send visitors who open the bare address to the interactive test page."""
    return RedirectResponse("/docs")


@app.get("/health")
def health():
    """The process is up."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """The model is loaded and /ask can answer."""
    if not model.is_loaded():
        raise HTTPException(status_code=503, detail="The model is still loading.")
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# A plain "def" (not "async def"): FastAPI runs it in a worker thread, so a slow
# answer doesn't freeze /health and the other routes while the model is busy
@app.post("/ask")
def ask(request: Request, image: UploadFile = File(...), question: str = Form(...)):
    if not model.is_loaded():
        raise HTTPException(status_code=503, detail="The model is still loading. Try again in a moment.")

    # Cheap checks first, before any CPU is spent on the image or the model
    if not limits.rate_limiter.allow(limits.client_key(request)):
        reject(429, f"Rate limit: {limits.RATE_LIMIT_PER_MINUTE} requests per minute. Try again shortly.",
               "rejected", {"Retry-After": "60"})
    if len(question) > limits.MAX_QUESTION_CHARS:
        reject(400, f"The question is longer than {limits.MAX_QUESTION_CHARS} characters.", "bad_request")
    data = image.file.read(limits.MAX_UPLOAD_BYTES + 1)
    if len(data) > limits.MAX_UPLOAD_BYTES:
        reject(413, f"The image is larger than {limits.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.", "bad_request")
    # Shed load instead of letting the line grow without limit
    if not limits.in_flight.acquire(blocking=False):
        reject(429, "The service is busy. Try again shortly.", "rejected", {"Retry-After": "30"})

    start = time.perf_counter()
    try:
        try:
            img = load_image(data)
        except ValueError:
            # A user mistake, not a server failure: counted separately so it never trips the error alert
            reject(400, "The uploaded file is not an image, or it is too large.", "bad_request")
        try:
            result = model.answer(img, question)
            db.log_request(question, result["latency_ms"], img.width, img.height, len(result["answer"]), model.MODEL_NAME)
        except Exception:
            ASK_REQUESTS.labels(status="error").inc()
            log.exception("ask failed", extra={"fields": {"status": "error"}})
            raise
        ASK_REQUESTS.labels(status="ok").inc()
        log.info("ask", extra={"fields": {"status": "ok", "latency_ms": result["latency_ms"]}})
        return result
    finally:
        limits.in_flight.release()
        ASK_LATENCY.observe(time.perf_counter() - start)
