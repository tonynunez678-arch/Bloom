"""Download the CLIP ONNX model files used by app/tagging.py.

    python -m scripts.download_clip

Uses the 8-bit quantized ONNX export of openai/clip-vit-base-patch32
published as Xenova/clip-vit-base-patch32 on Hugging Face (about 150 MB in
total). Files that already exist are skipped.
"""
import sys
import urllib.request
from pathlib import Path

from app.tagging import CLIP_MODEL_DIR, MODEL_FILES

REPO = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main"
SOURCES = {
    MODEL_FILES["vision"]: f"{REPO}/onnx/vision_model_quantized.onnx",
    MODEL_FILES["text"]: f"{REPO}/onnx/text_model_quantized.onnx",
    MODEL_FILES["tokenizer"]: f"{REPO}/tokenizer.json",
}


def main(dest: Path = CLIP_MODEL_DIR) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        target = dest / name
        if target.exists():
            print(f"have      {target}")
            continue
        print(f"download  {url}")
        tmp = target.with_suffix(target.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "bloom-clip-download/0.1"})
        with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as f:
            while chunk := resp.read(1 << 20):
                f.write(chunk)
        tmp.rename(target)
    print(f"CLIP model ready in {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else CLIP_MODEL_DIR))
