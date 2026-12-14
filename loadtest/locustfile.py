"""Load test for /ask. Each simulated user uploads a steel image with a question, waits 1 to 2 s, repeats.

    locust -f loadtest/locustfile.py --headless -u 5 -r 5 -t 2m --host http://127.0.0.1:7860 --csv results/load_u5
"""
import io
import os
import random
from pathlib import Path

from locust import HttpUser, between, task
from PIL import Image

IMAGE_DIR = Path(os.getenv("IMAGE_DIR", "~/code/edge-defect-inspect/data/neu-det/images/test")).expanduser()
QUESTIONS = [
    "What defect is visible on this steel surface?",
    "Where on the surface is the defect?",
    "Is this surface acceptable or defective?",
    "How many defects are visible?",
]


def load_images():
    images = [p.read_bytes() for p in sorted(IMAGE_DIR.glob("*.jpg"))[:50]]
    if not images:  # no dataset on this machine: fall back to one plain gray image
        buf = io.BytesIO()
        Image.new("RGB", (200, 200), "gray").save(buf, format="JPEG")
        images = [buf.getvalue()]
    return images


IMAGES = load_images()


class InspectionUser(HttpUser):
    wait_time = between(1, 2)

    @task
    def ask(self):
        self.client.post(
            "/ask",
            files={"image": ("steel.jpg", random.choice(IMAGES), "image/jpeg")},
            data={"question": random.choice(QUESTIONS)},
            timeout=120,
        )
