"""The actual finish CLI, with offline artifact trees; no repository or exchange writes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
MODELS = {"dlm": ("dlm", "vp_dlm_model.json"), "dlm2h": ("dlm", "vp_dlm_model.json"),
          "smc": ("smc_htf", "vp_smc_model.json"), "htf": ("smc_htf", "vp_htf_model.json"),
          "cfl": ("cfl", "vp_cfl_model.json"), "ema": ("ema", "vp_ema_model.json")}


class TestFinish(unittest.TestCase):
    def run_case(self, components, jobs):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td); root = d/"repo"; tool = root/"tools/yearly"
            tool.mkdir(parents=True); script = tool/"yearly_finish.py"
            shutil.copy(HERE/"yearly_finish.py", script)
            art = d/"artifacts"; art.mkdir()
            for key, (ok, checks) in components.items():
                job, model = MODELS[key]
                (art/job).mkdir(exist_ok=True)
                (root/model).write_text("INCUMBENT")
                (art/job/model).write_text("CANDIDATE")
                (art/job/(key+"_report.json")).write_text(json.dumps({"ok":ok,"why":"fit","checks":checks}))
            sidecar = d/"selected.json"
            env = dict(os.environ, YEARLY_SELECTED_REPORT=str(sidecar),
                       YEARLY_JOB_RESULTS=json.dumps({k:{"result":v} for k,v in jobs.items()}))
            result = subprocess.run([sys.executable, str(script), str(art), "test"], capture_output=True,
                                    text=True, env=env, check=True)
            tags = {k:(root/MODELS[k][1]).read_text() for k in components}
            return tags, set(json.loads(sidecar.read_text())["selected"]), result.stdout

    def test_each_producer_requires_isolated_bot_tests(self):
        jobs = {job:"success" for job,model in MODELS.values()}
        for checks, accepted in (({"A":{"corr":.99},"B":{}},False), ({"C":{}},False),
                                 ({"C":{"failed":["bot"]}},False), ({"C":{"failed":[]}},True)):
            with self.subTest(checks=checks):
                tags, selected, text = self.run_case({k:(True,checks) for k in MODELS},jobs)
                self.assertEqual(set(tags.values()), {"CANDIDATE" if accepted else "INCUMBENT"})
                self.assertEqual(selected, set(MODELS) if accepted else set())
                if not accepted: self.assertIn("итоговые тесты",text)

    def test_failed_cancelled_or_skipped_job_keeps_its_files(self):
        checks={"C":{"failed":[]}}
        for result in ("failure","cancelled","skipped",None):
            with self.subTest(result=result):
                jobs={"cfl":"success"}
                if result is not None: jobs["dlm"]=result
                tags,sel,_=self.run_case({"dlm":(True,checks),"dlm2h":(True,checks),"cfl":(True,checks)},jobs)
                self.assertEqual(tags,{"dlm":"INCUMBENT","dlm2h":"INCUMBENT","cfl":"CANDIDATE"})
                self.assertEqual(sel,{"cfl"})

    def test_successful_job_does_not_override_trainer_refusal(self):
        tags,sel,_=self.run_case({"ema":(False,{"C":{"failed":[]}})},{"ema":"success"})
        self.assertEqual((tags,sel),({"ema":"INCUMBENT"},set()))


if __name__=="__main__":
    unittest.main(verbosity=2)
