"""API tests. The real model is replaced with a fake, so these run in seconds."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import main, model


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "gray").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(model, "load", lambda: None)
    monkeypatch.setattr(model, "answer", lambda image, question: {"answer": f"fake answer to: {question}", "latency_ms": 1.0})
    with TestClient(main.app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ask_returns_answer_and_latency(client):
    r = client.post("/ask", files={"image": ("steel.png", png_bytes(), "image/png")}, data={"question": "What defect is visible?"})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "fake answer to: What defect is visible?"
    assert body["latency_ms"] >= 0


def test_ask_rejects_a_file_that_is_not_an_image(client):
    r = client.post("/ask", files={"image": ("notes.txt", b"hello", "text/plain")}, data={"question": "What is this?"})
    assert r.status_code == 400


def test_ask_requires_a_question(client):
    r = client.post("/ask", files={"image": ("steel.png", png_bytes(), "image/png")})
    assert r.status_code == 422


@pytest.mark.slow
def test_real_model_answers():
    """Loads the real SmolVLM (downloads it the first time). Run with: pytest -m slow"""
    model.load()
    result = model.answer(Image.new("RGB", (200, 200), "gray"), "Describe this image in one sentence.")
    assert isinstance(result["answer"], str) and result["answer"]
    assert result["latency_ms"] > 0
