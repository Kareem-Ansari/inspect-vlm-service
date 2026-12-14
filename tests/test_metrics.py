"""Tests for /metrics and /ready. Counters are shared by the whole process, so each test compares before and after."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from prometheus_client import REGISTRY

from app import db, main, model


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "gray").save(buf, format="PNG")
    return buf.getvalue()


def count(status):
    return REGISTRY.get_sample_value("ask_requests_total", {"status": status}) or 0.0


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(model, "load", lambda: None)
    monkeypatch.setattr(model, "is_loaded", lambda: True)
    monkeypatch.setattr(model, "answer", lambda image, question: {"answer": "fake", "latency_ms": 1.0})
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c


def ask(client, name="steel.png", data=None, kind="image/png"):
    return client.post("/ask", files={"image": (name, data or png_bytes(), kind)}, data={"question": "What defect?"})


def test_metrics_endpoint_serves_prometheus_text(client):
    r = client.get("/metrics")
    assert r.status_code == 200
    assert 'ask_requests_total{status="ok"}' in r.text
    assert "ask_latency_seconds_bucket" in r.text


def test_a_good_request_counts_as_ok_and_is_timed(client):
    ok, timed = count("ok"), REGISTRY.get_sample_value("ask_latency_seconds_count")
    assert ask(client).status_code == 200
    assert count("ok") == ok + 1
    assert REGISTRY.get_sample_value("ask_latency_seconds_count") == timed + 1


def test_a_text_file_returns_400_and_counts_as_bad_request_not_error(client):
    bad, err = count("bad_request"), count("error")
    assert ask(client, "notes.txt", b"hello", "text/plain").status_code == 400
    assert count("bad_request") == bad + 1
    assert count("error") == err


def test_a_model_failure_returns_500_and_counts_as_error(client, monkeypatch):
    def broken(image, question):
        raise RuntimeError("model crashed")

    monkeypatch.setattr(model, "answer", broken)
    err = count("error")
    assert ask(client).status_code == 500
    assert count("error") == err + 1


def test_ready_and_ask_return_503_while_the_model_is_loading(client, monkeypatch):
    monkeypatch.setattr(model, "is_loaded", lambda: False)
    assert client.get("/health").status_code == 200  # the process is up...
    assert client.get("/ready").status_code == 503   # ...but not ready to answer
    assert ask(client).status_code == 503


def test_ready_returns_200_once_the_model_is_loaded(client):
    assert client.get("/ready").json() == {"status": "ready"}
