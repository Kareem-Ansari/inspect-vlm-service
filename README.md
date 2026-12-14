# Inspection VLM service

A containerized web service that answers questions about inspection images. Upload a steel surface image, ask "What defect is visible?", and a small vision-language model (SmolVLM-256M) answers on CPU. Built with FastAPI, packaged with Docker, tested in CI, with every request logged to SQLite for SQL latency analysis.

**Live demo:** https://huggingface.co/spaces/kareem-ansari/inspect-vlm-service (interactive test page; the Space sleeps when idle, so the first request can take a minute)

## Results

**Load test against the live service** (Locust, 2 minutes per level, Hugging Face Space, 2 shared vCPUs, one container)

| Users | Requests | Failures | Requests/s | Median (ms) | 95th percentile (ms) |
|---|---|---|---|---|---|
| 1 | 31 | 0 | 0.26 | 2300 | 3100 |
| 5 | 53 | 0 | 0.45 | 9500 | 13000 |
| 10 | 58 | 0 | 0.48 | 18000 | 21000 |

**Same test against Docker on an Apple M4** (one container, CPU only)

| Users | Requests | Failures | Requests/s | Median (ms) | 95th percentile (ms) |
|---|---|---|---|---|---|
| 1 | 50 | 0 | 0.43 | 840 | 1100 |
| 5 | 98 | 0 | 0.83 | 4400 | 6300 |
| 10 | 89 | 0 | 0.74 | 11000 | 14000 |

No request failed in either test (379 in total). The live service saturates at about 0.5 requests per second and the M4 at about 0.8. The model answers one request at a time, so beyond that point extra users only wait in line: at 10 users on the live service the median response is 18 s, of which about 2 s is the model and the rest is queueing. Going from 5 to 10 users adds almost no throughput and doubles the wait.

**Single request, same image and question**

| Where it runs | Latency per answer |
|---|---|
| Directly on the M4 (40 requests) | 395 ms average, 459 ms 95th percentile |
| In Docker on the same M4 | about 870 ms |
| Live Space (2 shared vCPUs) | about 2,060 ms |

Latency also grows with the length of the answer, because the model generates it piece by piece: a one-sentence answer took 2.1 s on the live service and a full 96-token answer took 6.0 s. Answers are capped at 96 tokens so one long answer cannot hold up the queue.

**Other numbers:** Docker image 1.72 GB on disk (363 MB compressed), using the CPU-only PyTorch build. 8 fast tests and 1 slow test with the real model. CI runs the fast tests and builds the image on every push.

All load-test and SQL numbers come from files in `results/`.

## How it works

```mermaid
flowchart LR
    C[Client] -->|image + question| A["FastAPI: POST /ask"]
    A --> M["SmolVLM-256M (CPU)"]
    A --> D[("SQLite request log")]
    D --> Q["SQL analysis"]
```

- **`app/main.py`:** `GET /health` and `POST /ask`. A file that isn't an image gets a 400, so user mistakes don't count as server errors. `/ask` is a plain `def`, so FastAPI runs it in a worker thread and a slow answer doesn't freeze `/health`.
- **`app/model.py`:** loads the model once at startup, never per request. A lock lets one request use the model at a time, because the model already uses every CPU core. Each image is processed as a single 512-pixel tile, which suits small inspection images.
- **`app/db.py`:** writes one row per answered request (time, question, latency, image size, answer length, model). Values are passed as SQL parameters, and a test sends a question containing `DROP TABLE` to prove it is stored as plain text.
- **`analysis/queries.sql`:** requests, average and 95th-percentile latency per hour (window function, since SQLite has no percentile function); latency by image size; most common question words (recursive query, since SQLite has no split function). Output is in `results/sql_analysis.txt`.
- **`tests/test_api.py`:** the unit tests swap the model for a fake, so they run in under a second and CI never downloads the model.

## Run it yourself

Try the live service from the command line:

```bash
curl -F "image=@steel.jpg" -F "question=What defect is visible?" https://kareem-ansari-inspect-vlm-service.hf.space/ask
```

Or run it locally:

```bash
docker build -t inspect-vlm .
docker run --rm -p 7860:7860 inspect-vlm
# wait for "Application startup complete", then open http://127.0.0.1:7860/docs
```

Tests: `pip install -r requirements-dev.txt && pytest -m "not slow"`.

Deploy to the Space: `bash scripts/deploy_space.sh` (uploads only the Dockerfile, `requirements.txt` and `app/`).

## Limitations

- **Answer quality:** the base model has never seen steel defects. It says things like "a hole is visible" for an image of patches. The service, not the model's accuracy, is the point of this project; fine-tuning the model on NEU-DET is a separate follow-up.
- **Throughput:** one CPU container serves under one request per second. With a budget I would move the model to a GPU with batched serving and run two replicas behind a load balancer.
- **Load test setup:** the live test ran from a home connection against a free shared instance, so the numbers include network time and vary with other tenants. In the local test, client and server shared one laptop.
- **Storage:** the SQLite log lives inside the container and is lost when it stops. A real deployment would write to a mounted volume or a database service.

## Environment

Apple M4, macOS, Docker 29.10.1, Hugging Face Docker Space on CPU Basic (2 vCPU, 16 GB), Python 3.12, FastAPI, Transformers with `HuggingFaceTB/SmolVLM-256M-Instruct`, PyTorch (CPU), Locust.
