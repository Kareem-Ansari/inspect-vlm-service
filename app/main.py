"""FastAPI routes for the inspection service."""
import io
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from PIL import Image, UnidentifiedImageError

from app import db, model


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    model.load()  # once, at startup; never per request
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
    return {"status": "ok"}


# A plain "def" (not "async def"): FastAPI runs it in a worker thread, so a slow
# answer doesn't freeze /health and the other routes while the model is busy
@app.post("/ask")
def ask(image: UploadFile = File(...), question: str = Form(...)):
    try:
        img = load_image(image.file.read())
    except ValueError:
        raise HTTPException(status_code=400, detail="The uploaded file is not an image.")
    result = model.answer(img, question)
    db.log_request(question, result["latency_ms"], img.width, img.height, len(result["answer"]), model.MODEL_ID)
    return result
