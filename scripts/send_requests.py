"""Send a batch of questions to the running service, to fill the request log.

Start the server first (uvicorn app.main:app --port 8000), then in a second terminal:
    python scripts/send_requests.py ~/code/edge-defect-inspect/data/neu-det/images/test
"""
import random
import sys
from pathlib import Path

import httpx

QUESTIONS = [
    "What defect is visible on this steel surface?",
    "Where on the surface is the defect?",
    "Is this surface acceptable or defective?",
    "Describe the texture of this steel surface.",
    "How many defects are visible?",
]
URL = "http://127.0.0.1:8000/ask"
COUNT = 40

folder = Path(sys.argv[1]).expanduser()
images = sorted(folder.glob("*.jpg"))
if not images:
    sys.exit(f"No .jpg files found in {folder}")

random.seed(0)
for i in range(1, COUNT + 1):
    path, question = random.choice(images), random.choice(QUESTIONS)
    with path.open("rb") as f:
        r = httpx.post(URL, files={"image": (path.name, f, "image/jpeg")}, data={"question": question}, timeout=120)
    r.raise_for_status()
    body = r.json()
    print(f"{i:2d}/{COUNT}  {body['latency_ms']:7.1f} ms  {path.name:28s} {body['answer'][:60]}")
