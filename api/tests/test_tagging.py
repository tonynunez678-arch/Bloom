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
def test_real_clip_smoke():
    """Runs in CI after the model is downloaded.

    Checks the model loads and behaves sanely. It can't judge accuracy:
    that needs real labeled cafe photos (see scripts/eval_tagger.py).
    """
    tagger = ClipOnnxTagger()
    warm = Image.new("RGB", (400, 300), (190, 120, 60))
    cool = Image.new("RGB", (300, 400), (220, 230, 240))
    a, b = tagger.tag(warm), tagger.tag(cool)
    print("warm:", a, "\ncool:", b)
    for tags in (a, b):
        assert set(tags) == {n for names in LABELS.values() for n in names}
        for names in LABELS.values():
            assert sum(tags[n] for n in names) == pytest.approx(1, abs=1e-3)
    assert tagger.tag(warm) == a, "same image should give the same tags"
    assert a != b, "different images should give different tags"
    emb = tagger.embed_image(warm)
    assert emb.shape == (512,) and np.linalg.norm(emb) == pytest.approx(1, abs=1e-4)


def test_eval_tagger_counts_and_confusion(tmp_path):
    from scripts.eval_tagger import evaluate

    Image.new("RGB", (50, 50)).save(tmp_path / "a.jpg")

    class Always:
        name = "always"

        def tag(self, image):
            return {"natural": 0.1, "dim": 0.8, "bright": 0.1, "minimalist": 0.2, "cozy": 0.7, "industrial": 0.1}

    rows = [{"path": "a.jpg", "lighting": "dim", "style": "industrial"},
            {"path": "a.jpg", "lighting": "natural", "style": ""}]
    results, confusion = evaluate(rows, Always(), tmp_path)
    assert results["lighting"] == {"correct": 1, "wrong": 1}
    assert results["style"] == {"wrong": 1}
    assert confusion["style"][("industrial", "cozy")] == 1
