import os

import numpy as np
import pytest
from PIL import Image

from app.tagging import CLIP_MODEL_DIR, LABELS, MEAN, STD, ClipOnnxTagger, group_probabilities, preprocess


def test_preprocess_shape_and_center_crop():
    # Wide image: left half black, right half white. After center crop the
    # middle column boundary should still be in the middle.
    img = Image.new("RGB", (600, 300))
    img.paste((255, 255, 255), (300, 0, 600, 300))
    x = preprocess(img)
    assert x.shape == (1, 3, 224, 224)
    assert x.dtype == np.float32
    assert np.allclose(x[0, :, 0, 0], (0 - MEAN) / STD, atol=1e-5)
    assert np.allclose(x[0, :, 0, -1], (1 - MEAN) / STD, atol=1e-5)


def test_group_probabilities_sum_to_one_per_group():
    rng = np.random.default_rng(0)
    unit = lambda v: v / np.linalg.norm(v)  # noqa: E731
    label_embeds = {g: {n: unit(rng.normal(size=8)) for n in names} for g, names in LABELS.items()}
    target = label_embeds["style"]["cozy"]
    probs = group_probabilities(target, label_embeds)
    assert set(probs) == {n for names in LABELS.values() for n in names}
    for names in LABELS.values():
        assert sum(probs[n] for n in names) == pytest.approx(1, abs=1e-3)
    assert probs["cozy"] == max(probs[n] for n in LABELS["style"])


def test_missing_model_files_give_a_helpful_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="download_clip"):
        ClipOnnxTagger(tmp_path)


real_model = pytest.mark.skipif(
    not (CLIP_MODEL_DIR / "vision_model.onnx").exists() and not os.environ.get("REQUIRE_CLIP"),
    reason="CLIP model not downloaded (python -m scripts.download_clip)")


@real_model
def test_real_clip_tells_dark_from_bright():
    """Runs in CI after the model is downloaded."""
    tagger = ClipOnnxTagger()
    rng = np.random.default_rng(1)
    noise = rng.integers(0, 40, size=(300, 300, 3), dtype=np.uint8)
    dark = Image.fromarray(noise)                       # nearly black room
    bright = Image.fromarray(255 - noise)               # nearly white room
    d, b = tagger.tag(dark), tagger.tag(bright)
    for tags in (d, b):
        assert sum(tags[n] for n in LABELS["lighting"]) == pytest.approx(1, abs=1e-3)
        assert sum(tags[n] for n in LABELS["style"]) == pytest.approx(1, abs=1e-3)
    print("dark:", d, "\nbright:", b)
    assert d["dim"] > b["dim"]
    assert b["bright"] > d["bright"]
