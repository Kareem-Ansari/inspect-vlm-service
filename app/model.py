"""Loads SmolVLM once and answers a question about an image."""
import os
import time

MODEL_ID = os.getenv("MODEL_ID", "HuggingFaceTB/SmolVLM-256M-Instruct")
MAX_NEW_TOKENS = int(os.getenv("MAX_NEW_TOKENS", "96"))

_processor = None
_model = None


def load():
    """Load the processor and model into memory. Called once when the server starts."""
    global _processor, _model
    # Imported here so the unit tests, which use a fake model, don't need PyTorch installed
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor

    # One 512-pixel tile per image: inspection images are small, and the default
    # setting would cut each one into many tiles and slow every answer down
    _processor = AutoProcessor.from_pretrained(MODEL_ID, size={"longest_edge": 512})
    _model = AutoModelForImageTextToText.from_pretrained(MODEL_ID, torch_dtype=torch.float32)
    _model.eval()


def is_loaded():
    return _model is not None


def answer(image, question):
    """Return {"answer": text, "latency_ms": milliseconds} for one PIL image and one question."""
    import torch

    start = time.perf_counter()
    messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": question}]}]
    prompt = _processor.apply_chat_template(messages, add_generation_prompt=True)
    inputs = _processor(text=prompt, images=[image], return_tensors="pt")
    with torch.no_grad():
        output = _model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False)
    new_tokens = output[:, inputs["input_ids"].shape[1]:]  # drop the prompt, keep only the answer
    text = _processor.batch_decode(new_tokens, skip_special_tokens=True)[0].strip()
    return {"answer": text, "latency_ms": round((time.perf_counter() - start) * 1000, 1)}
