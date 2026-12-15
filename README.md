# Inspection VLM service

A containerized web service that answers questions about inspection images. Upload a steel surface image, ask what type of defect it shows, and a small vision-language model (SmolVLM-256M with a LoRA adapter fine-tuned on steel defects) answers on CPU. Built with FastAPI, packaged with Docker, tested in CI, with every request logged to SQLite for SQL latency analysis.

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

**Other numbers:** Docker image 1.72 GB on disk (363 MB compressed), using the CPU-only PyTorch build. 24 fast tests and 1 slow test with the real model. CI runs the fast tests and builds the image on every push.

All load-test and SQL numbers come from files in `results/`.

## How it works

```mermaid
flowchart LR
    C[Client] -->|image + question| A["FastAPI: POST /ask"]
    A --> M["SmolVLM-256M (CPU)"]
    A --> D[("SQLite request log")]
    D --> Q["SQL analysis"]
    A -->|/metrics| P[Prometheus]
    P --> G[Grafana dashboard]
    P --> R[Alert rules]
```

- **`app/main.py`:** `GET /health`, `GET /ready`, `GET /metrics` and `POST /ask`. A file that isn't an image gets a 400, so user mistakes don't count as server errors. `/ask` is a plain `def`, so FastAPI runs it in a worker thread and a slow answer doesn't freeze `/health`.
- **`app/model.py`:** loads the model once at startup, never per request, and merges the LoRA adapter named in `ADAPTER_ID` into it. A lock lets one request use the model at a time, because the model already uses every CPU core. Each image is processed as a single 512-pixel tile, which suits small inspection images.
- **`app/db.py`:** writes one row per answered request (time, question, latency, image size, answer length, model). Values are passed as SQL parameters, and a test sends a question containing `DROP TABLE` to prove it is stored as plain text.
- **`analysis/queries.sql`:** requests, average and 95th-percentile latency per hour (window function, since SQLite has no percentile function); latency by image size; most common question words (recursive query, since SQLite has no split function). Output is in `results/sql_analysis.txt`.
- **`tests/test_api.py`:** the unit tests swap the model for a fake, so they run in under a second and CI never downloads the model.

## How it runs in production

The live service exposes `/metrics`. Prometheus scrapes it every 15 seconds, Grafana shows the dashboard below, and two alert rules say when users are being hurt.

![Grafana dashboard during a 10-user load test](results/dashboard.png)

**What is measured:** requests per second by status (ok, bad request, rejected, error), the error rate, and median and 95th-percentile latency from a histogram. Latency is timed around the whole request, including time spent waiting for the model, because that is what a user feels.

**The two alerts** (`monitoring/alerts.yml`):

| Alert | Fires when | Why this threshold |
|---|---|---|
| HighErrorRate | more than 5% of `/ask` requests fail for 5 minutes | A bad upload returns 400 and is counted separately, so this only counts real server failures. 5% for 5 minutes ignores a single blip but catches a broken deploy |
| SlowAnswers | 95th-percentile latency is over 10 s for 10 minutes | A single user gets an answer in 2 to 3 s. Past 10 s the service is queueing badly and needs more capacity |

I alert only on what a user feels (failures and slow answers) and watch everything else on the dashboard. The 95th percentile matters more than the average because the average hides the slow tail: at 10 users the median was 18 s but one request in twenty took over 21 s.

![SlowAnswers alert firing](results/alert_firing.png)

To prove the alert works, I lowered SlowAnswers to 2 s for 1 minute, ran 10 users against the live service, and it fired. The screenshot is from that run; the committed rule has the real values.

**Abuse limits** (`app/limits.py`): the endpoint is public, so three guards keep one visitor or a flood from tying up the CPU.

| Guard | Limit | Reply when exceeded |
|---|---|---|
| Rate limit per visitor | 20 requests per minute | 429 with a `Retry-After` header |
| Requests running or waiting for the model | 12 | 429 "busy", so the line cannot grow without limit |
| Upload size, image size, question length | 5 MB, 20 megapixels, 300 characters | 413 or 400 |

Every guard runs before the model does, and rejected requests are counted under their own `rejected` status, so they never look like server errors on the dashboard or trip the error alert. The rate limit reads the visitor's address from a proxy header that can be faked, so it is best-effort; the cap on waiting requests holds regardless. The load tests above were run before the rate limit was added; to repeat them, set `RATE_LIMIT_PER_MINUTE=0` on the Space.

**Readiness:** `/health` says the process is up; `/ready` returns 503 until the model is loaded. The model loads in the background, so a request that arrives too early gets a clear 503 instead of a dropped connection.

**Logs:** one JSON object per line (`app/logging_setup.py`), so they can be searched by field.

**A limit of histograms:** Prometheus estimates percentiles from bucket counts, so the estimate can only be as fine as the buckets. My first buckets jumped from 16 s to 32 s, and under load every answer landed in that one bucket, so the dashboard showed a 31 s 95th percentile when Locust measured 21 s. I added buckets at 20 and 24 s.

Run the monitoring stack locally:

```bash
docker compose -f docker-compose.monitoring.yml up -d
# Prometheus: http://localhost:9090/targets    Grafana: http://localhost:3000
```

**What I would add with a budget:** a GPU instance with batched serving, two replicas behind a load balancer, Alertmanager sending alerts to email or Slack, a rate limiter shared across replicas (this one lives in one process), and access control on `/metrics` (it is public here, which is acceptable for a demo because it holds only counts and timings).

## Run it yourself

Try the live service from the command line:

```bash
curl -F "image=@steel.jpg" \
  -F "question=What type of defect is on this steel surface? Answer with one of: crazing, inclusion, patches, pitted surface, rolled-in scale, scratches." \
  https://kareem-ansari-inspect-vlm-service.hf.space/ask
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

- **Answer quality:** the base model had never seen steel defects and answered things like "a hole is visible" for an image of patches. The service now loads a LoRA adapter I fine-tuned on NEU-DET ([smolvlm-defect-lora](https://github.com/Kareem-Ansari/smolvlm-defect-lora)), which names the defect type correctly on 97.0% of 270 held-out images, up from 18.5%. It did not learn to locate or count defects, so only the defect-type question can be trusted. The load tests and latency figures above were measured with the base model; merging the adapter does not change the model's size or speed.
- **Throughput:** one CPU container serves under one request per second. With a budget I would move the model to a GPU with batched serving and run two replicas behind a load balancer.
- **Load test setup:** the live test ran from a home connection against a free shared instance, so the numbers include network time and vary with other tenants. In the local test, client and server shared one laptop.
- **Storage:** the SQLite log lives inside the container and is lost when it stops. A real deployment would write to a mounted volume or a database service.

## Environment

Apple M4, macOS, Docker 29.10.1, Hugging Face Docker Space on CPU Basic (2 vCPU, 16 GB), Python 3.12, FastAPI, Transformers with `HuggingFaceTB/SmolVLM-256M-Instruct`, PyTorch (CPU), Locust, Prometheus, Grafana.
