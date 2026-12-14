"""FastAPI routes for the inspection service."""
import io
import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import RedirectResponse
from PIL import Image, UnidentifiedImageError
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import db, logging_setup, model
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
    """Turn uploaded bytes into an RGB image, or raise ValueError if they aren't an image."""
    try:
        return Image.open(io.BytesIO(data)).convert("RGB")
    except (UnidentifiedImageError, OSError) as err:
        raise ValueError("not an image") from err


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
def ask(image: UploadFile = File(...), question: str = Form(...)):
    if not model.is_loaded():
        raise HTTPException(status_code=503, detail="The model is still loading. Try again in a moment.")
    start = time.perf_counter()
    try:
        try:
            img = load_image(image.file.read())
        except ValueError:
            # A user mistake, not a server failure: counted separately so it never trips the error alert
            ASK_REQUESTS.labels(status="bad_request").inc()
            raise HTTPException(status_code=400, detail="The uploaded file is not an image.")
        try:
            result = model.answer(img, question)
            db.log_request(question, result["latency_ms"], img.width, img.height, len(result["answer"]), model.MODEL_ID)
        except Exception:
            ASK_REQUESTS.labels(status="error").inc()
            log.exception("ask failed", extra={"fields": {"status": "error"}})
            raise
        ASK_REQUESTS.labels(status="ok").inc()
        log.info("ask", extra={"fields": {"status": "ok", "latency_ms": result["latency_ms"]}})
        return result
    finally:
        ASK_LATENCY.observe(time.perf_counter() - start)
