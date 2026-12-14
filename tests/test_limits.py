"""Tests for the abuse guards: rate limit, load shedding, and size limits."""
import io
import threading

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from prometheus_client import REGISTRY

from app import db, limits, main, model


def png_bytes(size=(200, 200)):
    buf = io.BytesIO()
    Image.new("RGB", size, "gray").save(buf, format="PNG")
    return buf.getvalue()


def count(status):
    return REGISTRY.get_sample_value("ask_requests_total", {"status": status}) or 0.0


@pytest.fixture
def calls():
    return []


@pytest.fixture
def client(monkeypatch, tmp_path, calls):
    def fake_answer(image, question):
        calls.append(question)
        return {"answer": "fake", "latency_ms": 1.0}

    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(model, "load", lambda: None)
    monkeypatch.setattr(model, "is_loaded", lambda: True)
    monkeypatch.setattr(model, "answer", fake_answer)
    with TestClient(main.app) as c:
        yield c


def ask(client, data=None, question="What defect?", headers=None):
    return client.post("/ask", files={"image": ("steel.png", data or png_bytes(), "image/png")},
                       data={"question": question}, headers=headers or {})


def test_rate_limit_returns_429_after_the_allowed_requests(client, monkeypatch, calls):
    monkeypatch.setattr(limits.rate_limiter, "per_minute", 3)
    rejected = count("rejected")
    assert [ask(client).status_code for _ in range(5)] == [200, 200, 200, 429, 429]
    assert len(calls) == 3  # the model never ran for the rejected requests
    assert count("rejected") == rejected + 2


def test_rate_limit_reply_says_when_to_retry(client, monkeypatch):
    monkeypatch.setattr(limits.rate_limiter, "per_minute", 1)
    ask(client)
    assert ask(client).headers["retry-after"] == "60"


def test_rate_limit_is_counted_per_visitor(client, monkeypatch):
    monkeypatch.setattr(limits.rate_limiter, "per_minute", 1)
    assert ask(client, headers={"x-forwarded-for": "203.0.113.1"}).status_code == 200
    assert ask(client, headers={"x-forwarded-for": "203.0.113.1"}).status_code == 429
    assert ask(client, headers={"x-forwarded-for": "203.0.113.2"}).status_code == 200


def test_rate_limit_window_slides():
    limiter = limits.RateLimiter(per_minute=2)
    assert [limiter.allow("a", now=t) for t in (0, 1, 2)] == [True, True, False]
    assert limiter.allow("a", now=61.5)  # the first two hits have aged out


def test_rate_limit_of_zero_means_no_limit():
    limiter = limits.RateLimiter(per_minute=0)
    assert all(limiter.allow("a", now=0) for _ in range(1000))


def test_busy_service_sheds_load_with_429(client, monkeypatch, calls):
    monkeypatch.setattr(limits, "in_flight", threading.BoundedSemaphore(1))
    limits.in_flight.acquire()  # pretend one request is already being answered
    assert ask(client).status_code == 429
    assert calls == []
    limits.in_flight.release()
    assert ask(client).status_code == 200  # and the slot is given back afterwards


def test_slot_is_released_even_when_the_model_fails(monkeypatch, tmp_path):
    def broken(image, question):
        raise RuntimeError("model crashed")

    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(model, "load", lambda: None)
    monkeypatch.setattr(model, "is_loaded", lambda: True)
    monkeypatch.setattr(model, "answer", broken)
    monkeypatch.setattr(limits, "in_flight", threading.BoundedSemaphore(1))
    with TestClient(main.app, raise_server_exceptions=False) as c:
        assert [ask(c).status_code for _ in range(3)] == [500, 500, 500]  # never 429: the slot came back each time


def test_an_oversized_upload_returns_413(client, monkeypatch, calls):
    monkeypatch.setattr(limits, "MAX_UPLOAD_BYTES", 1000)
    assert ask(client, data=b"x" * 5000).status_code == 413
    assert calls == []


def test_an_image_with_too_many_pixels_returns_400(client, monkeypatch, calls):
    monkeypatch.setattr(limits, "MAX_IMAGE_PIXELS", 100 * 100)
    assert ask(client, data=png_bytes((200, 200))).status_code == 400
    assert calls == []


def test_a_question_that_is_too_long_returns_400(client, calls):
    assert ask(client, question="x" * (limits.MAX_QUESTION_CHARS + 1)).status_code == 400
    assert calls == []
