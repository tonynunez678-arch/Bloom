"""Photo tagging with CLIP, run through ONNX Runtime (no PyTorch needed).

CLIP scores how well an image matches a sentence, so it can sort photos
into our own labels without custom training ("zero-shot"). Each label is
described by a few sentences; their embeddings are averaged.

Labels come in groups. Within a group the scores are a softmax, so they add
up to 1: a photo's lighting is spread across natural/dim/bright. The result
is one flat dict, e.g. {"natural": 0.7, "dim": 0.1, ..., "cozy": 0.6, ...},
which is what scoring.py reads.

Model files: run `python -m scripts.download_clip` once (needs internet
access to huggingface.co). They go to CLIP_MODEL_DIR.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

import numpy as np
from PIL import Image

LABELS: dict[str, dict[str, list[str]]] = {
    "lighting": {
        "natural": [
            "a cafe interior lit by natural daylight from large windows",
            "a sunny coffee shop with daylight streaming in",
        ],
        "dim": [
            "a dimly lit cafe interior with warm, moody lighting",
            "a dark, candle-lit coffee shop in the evening",
        ],
        "bright": [
            "a brightly lit cafe interior with strong overhead lights",
            "a coffee shop with bright white artificial lighting",
        ],
    },
    "style": {
        "minimalist": [
            "a minimalist cafe with clean lines, white walls and simple furniture",
            "a modern, sparse Scandinavian-style coffee shop",
        ],
        "cozy": [
            "a cozy cafe with soft armchairs, cushions, plants and warm wood",
            "a homey, snug coffee shop with comfortable seating",
        ],
        "industrial": [
            "an industrial-style cafe with exposed brick, concrete and metal",
            "a coffee shop in a converted warehouse with exposed ducts",
        ],
    },
}

CLIP_MODEL_DIR = Path(os.environ.get("CLIP_MODEL_DIR", Path(__file__).resolve().parents[1] / "models" / "clip"))
MODEL_FILES = {
    "vision": "vision_model.onnx",
    "text": "text_model.onnx",
    "tokenizer": "tokenizer.json",
}

# CLIP's own preprocessing constants.
IMAGE_SIZE = 224
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
LOGIT_SCALE = 100.0
EOS_ID = 49407


class Tagger(Protocol):
    name: str

    def tag(self, image: Image.Image) -> dict[str, float]: ...


def preprocess(image: Image.Image) -> np.ndarray:
    """Resize the short side to 224, center-crop, normalize. Returns 1x3x224x224."""
    img = image.convert("RGB")
    w, h = img.size
    scale = IMAGE_SIZE / min(w, h)
    img = img.resize((max(IMAGE_SIZE, round(w * scale)), max(IMAGE_SIZE, round(h * scale))),
                     Image.Resampling.BICUBIC)
    w, h = img.size
    left, top = (w - IMAGE_SIZE) // 2, (h - IMAGE_SIZE) // 2
    img = img.crop((left, top, left + IMAGE_SIZE, top + IMAGE_SIZE))
    arr = (np.asarray(img, dtype=np.float32) / 255.0 - MEAN) / STD
    return arr.transpose(2, 0, 1)[None]


def _normalize(x: np.ndarray) -> np.ndarray:
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()


def group_probabilities(image_embed: np.ndarray, label_embeds: dict[str, dict[str, np.ndarray]]) -> dict[str, float]:
    """Softmax over each group's labels. Embeddings must already be normalized."""
    out: dict[str, float] = {}
    for labels in label_embeds.values():
        names = list(labels)
        logits = np.array([LOGIT_SCALE * float(image_embed @ labels[n]) for n in names])
        for name, p in zip(names, _softmax(logits)):
            out[name] = round(float(p), 4)
    return out


class ClipOnnxTagger:
    name = "clip-vit-b32-onnx"

    def __init__(self, model_dir: Path = CLIP_MODEL_DIR):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        missing = [f for f in MODEL_FILES.values() if not (model_dir / f).exists()]
        if missing:
            raise FileNotFoundError(
                f"CLIP model files missing from {model_dir}: {missing}. "
                "Run `python -m scripts.download_clip`.")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = int(os.environ.get("CLIP_THREADS", "2"))
        self.vision = ort.InferenceSession(str(model_dir / MODEL_FILES["vision"]), opts,
                                           providers=["CPUExecutionProvider"])
        self.text = ort.InferenceSession(str(model_dir / MODEL_FILES["text"]), opts,
                                         providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(model_dir / MODEL_FILES["tokenizer"]))
        self.tokenizer.enable_truncation(77)
        self.tokenizer.enable_padding(pad_id=EOS_ID, pad_token="<|endoftext|>")
        # Label sentences never change, so embed them once.
        self.label_embeds = {
            group: {name: _normalize(self.embed_text(prompts).mean(axis=0)) for name, prompts in labels.items()}
            for group, labels in LABELS.items()
        }

    @staticmethod
    def _output(session, outputs, preferred: str) -> np.ndarray:
        names = [o.name for o in session.get_outputs()]
        return outputs[names.index(preferred)] if preferred in names else outputs[0]

    def embed_text(self, texts: list[str]) -> np.ndarray:
        enc = self.tokenizer.encode_batch(texts)
        feeds = {}
        for inp in self.text.get_inputs():
            if inp.name == "input_ids":
                feeds[inp.name] = np.array([e.ids for e in enc], dtype=np.int64)
            elif inp.name == "attention_mask":
                feeds[inp.name] = np.array([e.attention_mask for e in enc], dtype=np.int64)
        out = self.text.run(None, feeds)
        return _normalize(self._output(self.text, out, "text_embeds"))

    def embed_image(self, image: Image.Image) -> np.ndarray:
        name = self.vision.get_inputs()[0].name
        out = self.vision.run(None, {name: preprocess(image)})
        return _normalize(self._output(self.vision, out, "image_embeds"))[0]

    def tag(self, image: Image.Image) -> dict[str, float]:
        return group_probabilities(self.embed_image(image), self.label_embeds)
