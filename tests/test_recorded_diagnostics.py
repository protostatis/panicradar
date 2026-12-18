import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "diagnostics", ROOT / "scripts/cpm_replay/build_recorded_diagnostics.py"
)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class DiagnosticsTest(unittest.TestCase):
    def test_macro_active_and_warmup(self):
        src = ROOT / mod.MODELS["ppo_macro_wf_early"][0]
        active = mod.build(src, "ppo_macro_wf_early", "2018-12-27")
        self.assertEqual(active["decision_status"], "recorded replay frame")
        self.assertEqual(active["seed_disagreement"]["status"], "recorded")
        self.assertEqual(active["seed_disagreement"]["seed_count"], 8)
        self.assertEqual(active["delta_from_prior_frame"]["status"], "recorded")
        self.assertEqual(active["costs"]["status"], "recorded")
        self.assertIn("sha256", active["provenance"])
        warmup = mod.build(src, "ppo_macro_wf_early", "2018-12-20")
        self.assertIn("static warmup", warmup["decision_status"])
        self.assertEqual(warmup["inputs"]["status"], "unavailable")

    def test_adaptive_core_builds_from_replay_payload(self):
        src = ROOT / mod.MODELS["adaptive_core"][0]
        result = mod.build(src, "adaptive_core", "2026-12-17")
        self.assertEqual(result["identity"]["model"], "adaptive_core")
        self.assertEqual(result["allocation"]["status"], "recorded")
        self.assertEqual(result["seed_disagreement"]["seed_count"], 8)
        self.assertEqual(result["costs"]["status"], "unavailable")

    def test_missing_and_wrong_variant(self):
        with self.assertRaises(ValueError):
            mod.build(
                ROOT / mod.MODELS["ppo_macro_wf_early"][0], "adaptive_core", "2018-12-27"
            )
        with self.assertRaises(ValueError):
            mod.build(
                ROOT / mod.MODELS["ppo_macro_wf_early"][0],
                "ppo_macro_wf_early",
                "1900-01-01",
            )
        with self.assertRaises(ValueError):
            mod.build(ROOT / mod.MODELS["ppo_macro_wf_early"][0], "unknown", "2018-12-27")

    def test_malformed_weights_and_partial_seed_evidence(self):
        data = {
            "meta": {"model": "ppo_macro_wf_early", "seed_ids": ["0", "1"]},
            "frames": [
                {"d": "2026-01-01", "w": [0.6, 0.3, 0.1]},
                {"d": "2026-01-08", "w": [0.2, 0.2, 0.6]},
            ],
            "seeds": {"0": {"w": [[0.5, 0.3, 0.2], [0.4, 0.3, 0.3]]}},
        }
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "input.json"
            path.write_text(json.dumps(data))
            partial = mod.build(path, "ppo_macro_wf_early", "2026-01-08")
            self.assertEqual(partial["seed_disagreement"]["status"], "partial")
            self.assertEqual(partial["seed_disagreement"]["missing_seed_ids"], ["1"])
            data["frames"][1]["w"] = [float("nan"), 0, 0]
            path.write_text(json.dumps(data))
            bad = mod.build(path, "ppo_macro_wf_early", "2026-01-08")
            self.assertEqual(bad["allocation"]["status"], "unavailable")
            path.write_text("{")
            with self.assertRaises(json.JSONDecodeError):
                mod.build(path, "ppo_macro_wf_early", "2026-01-08")


if __name__ == "__main__":
    unittest.main()
