# Inspection VLM service

A containerized web service that answers questions about inspection images. Upload a steel surface image, ask "What defect is visible?", and a small vision-language model (SmolVLM-256M) answers on CPU. Built with FastAPI, packaged with Docker, tested in CI, with every request logged to SQLite for SQL latency analysis.

## Results

**Load test** (Locust, 2 minutes per level, service in Docker on an Apple M4, one container, CPU only)

| Users | Requests | Failures | Requests/s | Median (ms) | 95th percentile (ms) |
|---|---|---|---|---|---|
| 1 | 50 | 0 | 0.43 | 840 | 1100 |
| 5 | 98 | 0 | 0.83 | 4400 | 6300 |
| 10 | 89 | 0 | 0.74 | 11000 | 14000 |

The service saturates at about 0.8 requests per second. The model answers one request at a time, so beyond that point extra users only wait in line: at 10 users the median response is 11 s, of which about 1 s is the model and the rest is queueing. No request failed at any level (237 in total).

**Single request**

| Where it runs | Latency per answer |
|---|---|
| Directly on the M4 (40 requests) | 395 ms average, 459 ms 95th percentile |
| In Docker on the same M4 | about 870 ms |

Docker on a Mac runs inside a Linux virtual machine with fewer CPU cores, which roughly doubles the latency.

**Other numbers:** Docker image 1.72 GB on disk (363 MB compressed), using the CPU-only PyTorch build. 7 fast tests and 1 slow test with the real model. CI runs the fast tests and builds the image on every push.

All numbers come from files in `results/`.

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

```bash
docker build -t inspect-vlm .
docker run --rm -p 7860:7860 inspect-vlm
# wait for "Application startup complete", then open http://127.0.0.1:7860/docs
```

Or from the command line:

```bash
curl -F "image=@steel.jpg" -F "question=What defect is visible?" http://127.0.0.1:7860/ask
```

Tests: `pip install -r requirements-dev.txt && pytest -m "not slow"`.

## Limitations

- **Answer quality:** the base model has never seen steel defects. It says things like "a hole is visible" for an image of patches. The service, not the model's accuracy, is the point of this project; fine-tuning the model on NEU-DET is a separate follow-up.
- **Throughput:** one container on one CPU serves under one request per second. With a budget I would move the model to a GPU with batched serving and run two replicas behind a load balancer.
- **Load test setup:** client and server ran on the same laptop, so these numbers describe this machine, not a production server.
- **Storage:** the SQLite log lives inside the container and is lost when it stops. A real deployment would write to a mounted volume or a database service.

## Environment

Apple M4, macOS, Docker 29.10.1, Python 3.12, FastAPI, Transformers with `HuggingFaceTB/SmolVLM-256M-Instruct`, PyTorch (CPU), Locust.
