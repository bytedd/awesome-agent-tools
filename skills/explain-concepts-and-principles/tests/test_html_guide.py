"""Assemble the published examples, including a parent split into fragments."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_learning_plan import ROOT, example, validate


def fixture(folder):
    guide = (ROOT / "references/html-guide.md").read_text(encoding="utf-8")
    meta, demo = map(json.loads, re.findall(r"```json\n(.*?)\n```", guide, re.S))
    (folder / "sections").mkdir()
    (folder / "demos").mkdir()
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (folder / "demos/message.json").write_text(json.dumps(demo), encoding="utf-8")
    snippets = dict(re.findall(r"<!-- sections/([\w-]+).html -->\n(<section .*?</section>)",
                               guide, re.S))
    for chapter in meta["sections"]:
        for key in chapter.get("fragments", [chapter["id"]]):
            text = snippets.get(key, f'<section class="chapter" id="{key}">{chapter["title"]}</section>')
            (folder / f"sections/{key}.html").write_text(text, encoding="utf-8")
    return meta


class Guide(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.meta = fixture(self.root)
        self.output = self.root / "result.html"
        self.output.write_text("original", encoding="utf-8")

    def assemble(self, error=None):
        cmd = [sys.executable, str(ROOT / "scripts/assemble_html_guide.py"),
               "--meta", "meta.json", "--sections", "sections", "--demos", "demos",
               "--output", self.output.name]
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=25)
        html = self.output.read_text(encoding="utf-8")
        if error:
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(error, result.stderr)
            self.assertEqual(html, "original")
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('href="#deep-a"', html)
            self.assertIn('id="deep-a-1"', html)
            self.assertIn('data-demo="message"', html)
            self.assertNotIn("GUIDE:SECTION:", html)

    def test_handbook(self):
        self.assemble()

    def test_original_missing_anchor(self):
        chapter = self.meta["sections"][2]
        chapter["fragments"] = ["deep-a-1", "deep-a-2"]
        (self.root / "meta.json").write_text(json.dumps(self.meta), encoding="utf-8")
        parent = self.root / "sections/deep-a.html"
        child = parent.rename(self.root / "sections/deep-a-1.html")
        child.write_text('<section id="deep-a-1"></section>', encoding="utf-8")
        self.assemble("Anchor link #deep-a has no matching element id")

    def test_duplicate_id(self):
        (self.root / "sections/quiz.html").write_text(
            '<section id="quiz"><p id="intro"></p></section>', encoding="utf-8")
        self.assemble("Duplicate element id: #intro")

    def test_unknown_actor(self):
        path = self.root / "demos/message.json"
        steps = json.loads(path.read_text(encoding="utf-8"))
        steps[0]["active"] = ["missing-actor"]
        path.write_text(json.dumps(steps), encoding="utf-8")
        self.assemble('active references "missing-actor"')

    def test_valid_html_cannot_prove_order(self):
        plan = example()
        plan["output_format"] = "html"
        plan["topics"].reverse()
        for topic, chapter in zip(plan["topics"], self.meta["sections"]):
            topic["section_id"] = chapter["id"]
        self.assemble()
        errors = validate(plan, "final", meta=self.meta)
        self.assertIn("verify: prerequisite repro", "\n".join(errors))

    def test_revision_preserves_demo_and_checks_directory(self):
        self.assemble()
        before = self.output.read_text(encoding="utf-8")
        flow = self.root / "sections/flow.html"
        diagram = '<figure class="diagram-box">任务说明 → 助手 → 报告</figure>'
        flow.write_text(flow.read_text(encoding="utf-8").replace(
            "</section>", diagram + "</section>"), encoding="utf-8")
        self.assemble()
        self.assertEqual(self.output.read_text(encoding="utf-8").replace(diagram, ""), before)
        plan = example()
        plan["output_format"] = "html"
        checker = [sys.executable, str(ROOT / "scripts/check_learning_plan.py"),
                   "plan.json", "--phase", "final", "--meta", "meta.json"]
        for last, code in [("deep-a-1", 0), ("intro", 1)]:
            for topic, section in zip(plan["topics"], ["intro", "flow", last]):
                topic["section_id"] = section
            (self.root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
            result = subprocess.run(checker, cwd=self.root, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, code, result.stderr)
            if code:
                self.assertIn("out of order", result.stderr)

    def test_extend_standalone_guide(self):
        self.assemble()
        before = self.output.read_text(encoding="utf-8")
        skeleton = before.replace("</main>", "<!-- GUIDE:SECTION:extra -->\n</main>")
        skeleton = skeleton.replace("</nav>", '<a href="#extra">继续</a></nav>', 1)
        (self.root / "skeleton.html").write_text(skeleton, encoding="utf-8")
        extra = self.root / "additions"
        extra.mkdir()
        fragment = '<section id="extra" class="chapter">补充说明</section>'
        (extra / "extra.html").write_text(fragment, encoding="utf-8")
        cmd = [sys.executable, str(ROOT / "scripts/assemble_html_guide.py"),
               "--skeleton", "skeleton.html", "--sections", "additions", "--output", "extended.html"]
        result = subprocess.run(cmd, cwd=self.root, text=True, capture_output=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(encoding="utf-8"), before)
        self.assertEqual((self.root / "extended.html").read_text(encoding="utf-8"),
                         skeleton.replace("<!-- GUIDE:SECTION:extra -->", fragment))
