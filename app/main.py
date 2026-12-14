"""FastAPI routes for the inspection service."""
import io
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from app import model


@asynccontextmanager
async def lifespan(app: FastAPI):
    model.load()  # once, at startup; never per request
    yield


app = FastAPI(title="Inspection VLM service", lifespan=lifespan)


def load_image(data: bytes) -> Image.Image:
    """Turn uploaded bytes into an RGB image, or raise ValueError if they aren't an image."""
    try:
        return Image.open(io.BytesIO(data)).convert("RGB")
    except (UnidentifiedImageError, OSError) as err:
        raise ValueError("not an image") from err


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask")
async def ask(image: UploadFile = File(...), question: str = Form(...)):
    try:
        img = load_image(await image.read())
    except ValueError:
        raise HTTPException(status_code=400, detail="The uploaded file is not an image.")
    return model.answer(img, question)
