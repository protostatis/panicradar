import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("diagnostics", ROOT / "scripts/cpm_replay/build_recorded_diagnostics.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class DiagnosticsTest(unittest.TestCase):
    def test_macro_active_and_warmup(self):
        src = ROOT / mod.MODELS["ppo_macro_wf_early"][0]
        active = mod.build(src, "ppo_macro_wf_early", "2018-12-27")
        self.assertEqual(active["decision_status"], "recorded replay frame")
        self.assertEqual(active["seed_disagreement"]["seed_count"], 8)
        self.assertEqual(active["delta_from_prior_frame"]["status"], "recorded")
        warmup = mod.build(src, "ppo_macro_wf_early", "2018-12-20")
        self.assertIn("static warmup", warmup["decision_status"])
        self.assertEqual(warmup["inputs"]["status"], "unavailable")

    def test_missing_and_wrong_variant(self):
        with self.assertRaises(ValueError): mod.build(ROOT / mod.MODELS["ppo_macro_wf_early"][0], "adaptive_core", "2018-12-27")
        with self.assertRaises(ValueError): mod.build(ROOT / mod.MODELS["ppo_macro_wf_early"][0], "ppo_macro_wf_early", "1900-01-01")

    def test_malformed_and_missing_seed_evidence(self):
        data = {"meta": {"model":"ppo_macro_wf_early"}, "frames":[{"d":"x","w":[1,0,0]}], "seeds":{}}
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"input.json"; p.write_text(json.dumps(data))
            out=mod.build(p,"ppo_macro_wf_early","x")
            self.assertEqual(out["seed_disagreement"]["status"],"unavailable")
            data["frames"][0]["w"]=[float("nan"),0,0]; p.write_text(json.dumps(data))
            out=mod.build(p,"ppo_macro_wf_early","x")
            self.assertEqual(out["allocation"]["status"],"unavailable")
            p.write_text("{")
            with self.assertRaises(json.JSONDecodeError): mod.build(p,"ppo_macro_wf_early","x")


if __name__ == "__main__": unittest.main()
