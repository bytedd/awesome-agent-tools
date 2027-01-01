"""Contract tests for both generations of the read-only plan checker."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_learning_plan import validate


def example():
    guide = (ROOT / "references/teaching-workflow.md").read_text(encoding="utf-8")
    return next(plan for plan in map(json.loads, re.findall(r"```json\n(.*?)\n```", guide, re.S))
                if plan.get("mode") == "project")


def legacy():
    return dict(goal="understand", output_format="chat", known=[], topics=[
        dict(id="a", title="first", requires=[], status="explained"),
        dict(id="b", title="second", requires=["a"], status="explained")
    ], branches=[dict(id="branch", at="a", resume="b", question="how?", decision="asked")])


def resume(topic):
    return dict(topic=topic, question="how?", last_result="first", next_action="continue")


class LearningPlan(unittest.TestCase):
    def setUp(self):
        self.plan = example()
        self.topics = self.plan["topics"]

    def invalid(self, fragment, phase="final", **kwargs):
        try:
            errors = validate(self.plan, phase, **kwargs)
        except ValueError as exc:
            errors = [str(exc)]
        self.assertIn(fragment, "\n".join(errors))

    def test_versions(self):
        self.plan = legacy()
        self.assertEqual(validate(self.plan, "final"), [])
        self.plan["version"] = 1
        self.assertEqual(validate(self.plan, "final"), [])
        self.plan["branches"][0]["resume"] = "a"
        self.invalid("resume must be b")
        for version in (3, True, "2", 2.0):
            self.plan["version"] = version
            self.invalid("version")

    def test_project_teaching_order_vs_runtime(self):
        self.plan["traces"][0]["steps"].extend(["repro", "verify"])
        self.assertEqual(validate(self.plan, "final"), [])
        self.topics.reverse()
        self.invalid("verify: prerequisite repro", "plan")

    def test_graph(self):
        self.topics[0]["requires"] = ["missing"]
        self.invalid("missing")
        self.topics[0]["requires"] = ["choose"]
        self.invalid("cycle")
        self.topics[0]["id"] = "choose"
        self.invalid("Duplicate")

    def test_generic_progress(self):
        self.plan = legacy()
        self.plan.update(version=2, mode="concept", branches=[])
        for topic in self.plan["topics"]:
            topic.update(question="why?", answer="because", understanding="unknown")
        self.assertEqual(validate(self.plan, "final"), [])
        last = self.plan["topics"][-1]
        last["status"] = "planned"
        del last["answer"]
        self.assertEqual(validate(self.plan, "plan"), [])
        self.invalid("not yet explained")
        last.update(status="explained", answer="context", understanding="needs_help")
        self.invalid("needs_help")
        last["understanding"] = "confirmed"
        self.invalid("confirmation")
        last["confirmation"] = "Reader explained the result."
        self.assertEqual(validate(self.plan, "final"), [])
        last["question"] = " "
        self.invalid("question", "plan")

    def test_branch_decisions_and_resume(self):
        branch = dict(id="context", at="verify", question="why?", resume=resume("verify"))
        self.plan["branches"].append(branch)
        for state in ("accepted", "unasked"):
            branch["decision"] = state
            self.assertEqual(validate(self.plan, "plan"), [])
            self.invalid("context")
        for state in ("asked", "deferred", "completed"):
            branch["decision"] = state
            self.assertEqual(validate(self.plan, "final"), [])
        branch["resume"] = resume("gone")
        self.invalid("gone")

    def test_nested_return(self):
        outer = dict(id="outer", at="repro", question="how?", resume=resume("verify"), decision="accepted")
        inner = dict(id="inner", at="verify", question="why?", resume=resume("outer"), decision="accepted")
        self.plan.update(branches=[outer, inner], checkpoint=resume("inner"))
        self.assertEqual(validate(self.plan, "plan"), [])
        outer["resume"] = resume("inner")
        self.invalid("inner", "plan")
        outer["resume"] = resume("verify")
        inner["decision"] = outer["decision"] = "completed"
        self.invalid("checkpoint")
        self.plan["checkpoint"] = None
        self.assertEqual(validate(self.plan, "final"), [])

    def test_evidence_and_decision(self):
        self.topics[0]["evidence"] = ["bad-ref"]
        self.invalid("bad-ref", "plan")
        self.topics[0]["evidence"] = ["fix"]
        self.topics[-1]["design"]["cost"] = ""
        self.invalid("cost")
        del self.topics[-1]["design"]
        self.invalid("design")

    def test_traces(self):
        self.plan["traces"][1]["steps"] = ["oops"]
        self.invalid("oops")
        self.plan["traces"][1]["steps"] = ["choose"]
        self.plan["traces"].pop()
        self.plan["traces"].pop()
        self.invalid("contrast")
        self.plan["traces"][0]["result"] = ""
        self.invalid("result")

    def test_cli_partial_and_malformed(self):
        self.plan.update(scope="partial", traces=[])
        self.invalid("limitations")
        self.plan["limitations"] = "Only instructions available"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            command = [sys.executable, str(ROOT / "scripts/check_learning_plan.py"),
                       str(path), "--phase", "final"]
            for raw, expected in [(json.dumps(self.plan), 0), ("{", 1), ("null", 1)]:
                path.write_text(raw, encoding="utf-8")
                result = subprocess.run(command, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                if not expected:
                    self.assertIn("部分分析", result.stdout)
                self.assertEqual(path.read_text(encoding="utf-8"), raw)

    def test_directory(self):
        self.plan["output_format"] = "html"
        meta = {"sections": [{"id": "a", "children": [{"id": "b"}]}, {"id": "end"}]}
        for topic, section in zip(self.topics, ["a", "a", "b"]):
            topic["section_id"] = section
        self.assertEqual(validate(self.plan, "final", meta=meta), [])
        self.topics[1]["section_id"] = "gone"
        self.invalid("gone", meta=meta)
        self.topics[1]["section_id"] = "end"
        self.invalid("order", meta=meta)
        meta["sections"][1]["id"] = "b"
        self.invalid("Duplicate", meta=meta)

    def test_instruction_cannot_prove_motivation(self):
        self.topics[-1]["design"]["basis"] = "author"
        self.invalid("author")
        self.plan["evidence"].append(dict(id="intent", kind="author", ref="design.md#why"))
        self.topics[-1]["evidence"].append("intent")
        self.assertEqual(validate(self.plan, "final"), [])

    def test_branch_losing_return_point(self):
        self.topics[-1]["status"] = "planned"
        self.plan["branches"] = [
            dict(id="deep", at="verify", question="why?", decision="accepted", resume=None)
        ]
        self.invalid("resume", "plan")
        self.plan["branches"][0]["resume"] = resume("choose")
        self.assertEqual(validate(self.plan, "plan"), [])

    def test_narrative_relations_are_not_prerequisites(self):
        self.plan["relations"] = [{"from": "verify", "to": "repro", "kind": "parallel"}]
        self.assertEqual(validate(self.plan, "final"), [])
        self.plan["relations"][0]["to"] = "absent"
        self.invalid("absent")

    def test_unknowns_and_scope(self):
        self.topics[0]["evidence"] = []
        self.invalid("missing evidence")
        self.plan.update(scope="partial", limitations="Missing the fix playbook.")
        self.invalid("unknown")
        self.topics[0].update(unknown="Reproduction rules", answer="Cannot confirm.")
        self.assertEqual(validate(self.plan, "final"), [])
