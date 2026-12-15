"""API tests. The real model is replaced with a fake, so these run in seconds."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import db, main, model


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "gray").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))  # a fresh, empty database for every test
    monkeypatch.setattr(model, "load", lambda: None)
    monkeypatch.setattr(model, "is_loaded", lambda: True)
    monkeypatch.setattr(model, "answer", lambda image, question: {"answer": f"fake answer to: {question}", "latency_ms": 1.0})
    with TestClient(main.app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_root_redirects_to_the_docs_page(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/docs"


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


def test_ask_logs_one_row_per_request(client):
    for question in ("What defect is visible?", "Where is it?"):
        client.post("/ask", files={"image": ("steel.png", png_bytes(), "image/png")}, data={"question": question})
    rows = db.connect().execute("SELECT question, latency_ms, image_w, image_h, answer_chars, model FROM requests ORDER BY id").fetchall()
    assert len(rows) == 2
    assert rows[0] == ("What defect is visible?", 1.0, 200, 200, len("fake answer to: What defect is visible?"), model.MODEL_NAME)


def test_a_rejected_upload_is_not_logged(client):
    client.post("/ask", files={"image": ("notes.txt", b"hello", "text/plain")}, data={"question": "What is this?"})
    assert db.connect().execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0


def test_a_question_with_quotes_is_stored_as_text(client):
    question = "Robert'); DROP TABLE requests;--"
    client.post("/ask", files={"image": ("steel.png", png_bytes(), "image/png")}, data={"question": question})
    assert db.connect().execute("SELECT question FROM requests").fetchone()[0] == question


@pytest.mark.slow
def test_real_model_answers():
    """Loads the real SmolVLM (downloads it the first time). Run with: pytest -m slow"""
    model.load()
    result = model.answer(Image.new("RGB", (200, 200), "gray"), "Describe this image in one sentence.")
    assert isinstance(result["answer"], str) and result["answer"]
    assert result["latency_ms"] > 0
