# Inspection VLM service

Upload an inspection image, ask a question about it, and get an answer from a small vision-language model (SmolVLM-256M) behind a FastAPI service.

Work in progress: results table, live link and architecture diagram to come.

## Run it

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install torch && pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --port 8000   # then open http://127.0.0.1:8000/docs
```

## Tests

```bash
pytest -m "not slow"   # fast, fake model
pytest -m slow         # real model
```
