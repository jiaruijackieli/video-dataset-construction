"""
CPU tests for the SAV code. No weights are downloaded.

  python -m unittest discover -s tests -v      (run from sav/)

The synthetic tests plant a class signal in a few heads and check SAV finds
those heads and classifies held-out examples. The hook tests build a tiny,
randomly initialised Qwen2.5-VL from a config and check the recorder grabs
the right per-head vectors from the language model (not the vision tower).
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from sav import SAVClassifier, load_models, save_models, union_heads  # noqa: E402
from run_sav import average_precision  # noqa: E402

L, H, D = 6, 4, 16
SIGNAL_HEADS = [(1, 2), (3, 0), (4, 3), (5, 1)]


def all_heads():
    return torch.tensor([(l, m) for l in range(L) for m in range(H)])


def synthetic(n_per_class, seed, signal=3.0):
    """Noise everywhere; in SIGNAL_HEADS, 'yes' and 'no' examples point opposite ways."""
    g = torch.Generator().manual_seed(seed)
    direction = torch.randn(len(SIGNAL_HEADS), D, generator=torch.Generator().manual_seed(1234))
    acts, labels = [], []
    for cls, sign in (("yes", 1.0), ("no", -1.0)):
        x = torch.randn(n_per_class, L * H, D, generator=g)
        for j, (l, m) in enumerate(SIGNAL_HEADS):
            x[:, l * H + m] += sign * signal * direction[j]
        acts.append(x)
        labels += [cls] * n_per_class
    return torch.cat(acts), labels


class TestSAV(unittest.TestCase):
    def test_selects_signal_heads(self):
        acts, labels = synthetic(10, seed=0)
        clf = SAVClassifier(k=len(SIGNAL_HEADS)).fit(acts, all_heads(), labels)
        self.assertEqual({tuple(h) for h in clf.heads.tolist()}, set(SIGNAL_HEADS))
        self.assertTrue(torch.all(clf.head_accuracy == 1.0))

    def test_classifies_held_out(self):
        acts, labels = synthetic(10, seed=0)
        test_acts, test_labels = synthetic(50, seed=1)
        clf = SAVClassifier(k=4).fit(acts, all_heads(), labels)
        pred = clf.predict(test_acts, all_heads())
        acc = sum(p == t for p, t in zip(pred, test_labels)) / len(test_labels)
        self.assertGreater(acc, 0.95)

    def test_noise_only_is_near_chance(self):
        g = torch.Generator().manual_seed(5)
        acts = torch.randn(20, L * H, D, generator=g)
        labels = ["yes"] * 10 + ["no"] * 10
        test = torch.randn(200, L * H, D, generator=g)
        truth = ["yes"] * 100 + ["no"] * 100
        clf = SAVClassifier(k=5).fit(acts, all_heads(), labels)
        acc = sum(p == t for p, t in zip(clf.predict(test, all_heads()), truth)) / 200
        self.assertLess(abs(acc - 0.5), 0.15)

    def test_tie_break_only_reorders_equal_accuracy(self):
        acts, labels = synthetic(6, seed=3, signal=1.0)
        a = SAVClassifier(k=L * H, tie_break="none").fit(acts, all_heads(), labels)
        b = SAVClassifier(k=L * H, tie_break="margin").fit(acts, all_heads(), labels)
        # accuracies must come out sorted the same way under both rules
        self.assertTrue(torch.equal(a.head_accuracy, b.head_accuracy))
        self.assertTrue(torch.all(b.head_accuracy[:-1] >= b.head_accuracy[1:]))

    def test_restricted_activations_match_full(self):
        acts, labels = synthetic(10, seed=0)
        test_acts, _ = synthetic(20, seed=2)
        clf = SAVClassifier(k=6).fit(acts, all_heads(), labels)
        sub_heads = union_heads({"x": clf})
        pos = [l * H + m for l, m in sub_heads.tolist()]
        full = clf.votes(test_acts, all_heads())
        restricted = clf.votes(test_acts[:, pos], sub_heads)
        self.assertTrue(torch.equal(full, restricted))

    def test_missing_head_raises(self):
        acts, labels = synthetic(10, seed=0)
        clf = SAVClassifier(k=4).fit(acts, all_heads(), labels)
        with self.assertRaises(ValueError):
            clf.predict(acts[:, :2], all_heads()[:2])

    def test_save_load_roundtrip(self):
        acts, labels = synthetic(10, seed=0)
        clf = SAVClassifier(k=4).fit(acts, all_heads(), labels)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.pt")
            save_models(path, {"lab": clf}, {"model": "test"})
            meta, models = load_models(path)
        self.assertEqual(meta["model"], "test")
        self.assertEqual(models["lab"].predict(acts, all_heads()), clf.predict(acts, all_heads()))

    def test_average_precision(self):
        self.assertAlmostEqual(average_precision([0.9, 0.8, 0.1], [True, True, False]), 1.0)
        self.assertAlmostEqual(average_precision([0.9, 0.8, 0.1], [False, True, True]), (1 / 2 + 2 / 3) / 2)


class TestCLI(unittest.TestCase):
    """fit -> predict -> eval through run_sav.py on a synthetic activation file."""

    def test_end_to_end(self):
        acts, labels = synthetic(12, seed=0)
        entries = [{"video": f"clip_{i}.mp4", "label": "cam_motion.test", "answer": a,
                    "score": 0.6 if a == "yes" else 0.4} for i, a in enumerate(labels)]
        with tempfile.TemporaryDirectory() as d:
            acts_path = os.path.join(d, "acts.pt")
            torch.save({"meta": {"model": "synthetic"}, "entries": entries,
                        "heads": all_heads(), "acts": acts.half()}, acts_path)
            run = lambda *a: subprocess.run([sys.executable, "run_sav.py", *a], cwd=os.path.dirname(HERE),
                                            capture_output=True, text=True, check=True).stdout
            run("fit", "-a", acts_path, "-o", os.path.join(d, "m.pt"), "--k", "4")
            run("predict", "-m", os.path.join(d, "m.pt"), "-a", acts_path, "-o", os.path.join(d, "p.json"))
            with open(os.path.join(d, "p.json")) as f:
                pred = json.load(f)
            self.assertEqual(len(pred), len(entries))
            self.assertTrue(all((p["score"] > 0.5) == (e["answer"] == "yes") for p, e in zip(pred, entries)))
            out = run("eval", "-a", acts_path, "--folds", "3", "--repeats", "1", "--k", "1", "4",
                      "-o", os.path.join(d, "r.json"))
            self.assertIn("VQAScore", out)
            with open(os.path.join(d, "r.json")) as f:
                report = json.load(f)
            self.assertGreater(report["cam_motion.test"]["sav"]["4"]["acc"], 0.9)


class TestHeadRecorder(unittest.TestCase):
    """Hooks on a tiny random Qwen2.5-VL (built from a config, no download)."""

    @classmethod
    def setUpClass(cls):
        try:
            from transformers import Qwen2_5_VLConfig, Qwen2_5_VLForConditionalGeneration
        except ImportError:
            raise unittest.SkipTest("transformers with Qwen2.5-VL not installed")
        torch.manual_seed(0)
        config = Qwen2_5_VLConfig(
            text_config=dict(hidden_size=64, intermediate_size=128, num_hidden_layers=3,
                             num_attention_heads=4, num_key_value_heads=2, vocab_size=200,
                             rope_scaling={"type": "mrope", "mrope_section": [2, 3, 3]}),
            vision_config=dict(depth=2, hidden_size=32, intermediate_size=64, num_heads=2,
                               out_hidden_size=64, fullatt_block_indexes=[1]),
            vocab_size=200,
        )
        config._attn_implementation = "eager"
        cls.model = Qwen2_5_VLForConditionalGeneration(config).eval()

    def test_finds_language_model_layers_only(self):
        from extract_heads import HeadRecorder
        rec = HeadRecorder(self.model)
        self.assertEqual((rec.num_layers, rec.num_heads, rec.head_dim), (3, 4, 16))
        self.assertEqual(len(rec.heads), 12)

    def test_captures_last_token_per_head(self):
        from extract_heads import HeadRecorder
        rec = HeadRecorder(self.model)
        ids = torch.randint(0, 200, (1, 7))

        # independent reference: the self_attn output at the last token must equal
        # o_proj(concat of the per-head vectors the recorder returns)
        attn_out = {}
        handles = [self.model.get_submodule(f"model.language_model.layers.{l}.self_attn")
                   .register_forward_hook(lambda mod, a, out, l=l: attn_out.__setitem__(l, out[0][0, -1]))
                   for l in range(3)]
        with torch.no_grad(), rec.attached():
            self.model(input_ids=ids)
        for h in handles:
            h.remove()

        acts = rec.last_token().view(3, 4, 16)
        for l in range(3):
            o_proj = self.model.get_submodule(f"model.language_model.layers.{l}.self_attn.o_proj")
            recon = o_proj(acts[l].reshape(-1))
            self.assertTrue(torch.allclose(recon, attn_out[l], atol=1e-5))

    def test_restricted_heads(self):
        from extract_heads import HeadRecorder
        keep = torch.tensor([(0, 1), (2, 3)])
        full, part = HeadRecorder(self.model), HeadRecorder(self.model, keep=keep)
        ids = torch.randint(0, 200, (1, 5))
        with torch.no_grad():
            with full.attached():
                self.model(input_ids=ids)
            with part.attached():
                self.model(input_ids=ids)
        a, b = full.last_token().view(3, 4, 16), part.last_token()
        self.assertTrue(torch.allclose(b[0], a[0, 1]) and torch.allclose(b[1], a[2, 3]))


if __name__ == "__main__":
    unittest.main()
