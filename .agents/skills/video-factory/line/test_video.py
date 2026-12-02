"""Tests for the gates and moves a real bug could break.

Run from this folder:  python3 -m unittest test_video
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
TODAY = date.today()
RECENT = (TODAY - timedelta(days=5)).isoformat()

BRIEF = """## Summary
- Starship flew again; the tree says the merger case is about shared heat shields
## Hook
Starship flight 12 flew on %s.
## Tree
Tesla and SpaceX, materials branch
## Node
Stainless steel alloys, shared
## Claim
The two trees share their materials node.
## For
Engineers who follow Tesla and SpaceX
## The number
Flights to date
## Working title
The shared alloy
## Levi owns
Tesla shares
## Payments
None from any company covered
""" % RECENT

# Figure-free narration, so only the beats a test writes carry figures.
FILLER = "The rocket stands on the pad and the engineers walk around it slowly."  # 13 words


class LineCase(unittest.TestCase):
    """Each test gets its own factory home and video folder, and a ticket that has reached the script stage."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.env = dict(os.environ, VIDEO_FACTORY_HOME=str(self.root / "home"), VIDEO_ENGINE=str(self.root / "engine"))
        out = self.line("new", "--title", "Shared alloy", "--request", "Tesla and SpaceX share a tech tree.")
        self.id = out.splitlines()[0].split(": ")[1]
        self.folder = self.root / "home" / "tickets" / self.id
        self.line("brief", self.id, "-", stdin=BRIEF)
        self.line("levi", self.id, "--about", "The idea", "--approves", "idea", "yes go")
        self.line("update", self.id, "--stage", "research", "--note", "Research next.")
        self.write_research()
        self.assertIn("GATE: PASS", self.line("gate", self.id))
        self.line("update", self.id, "--stage", "script", "--note", "Director next.")
        self.video = self.root / "video"
        for n in range(1, 5):
            self.write_chapter("0%d-part" % n, [("Falcon 9 flew 165 times this year.", "f02")] if n > 1 else [])
        self.line("update", self.id, "--video", str(self.video), "--note", "Video folder set.")

    def line(self, *args, stdin=None, ok=True):
        done = subprocess.run([sys.executable, str(HERE / "video.py")] + list(args), input=stdin, capture_output=True, text=True, env=self.env)
        if ok and done.returncode:
            self.fail("%s failed: %s" % (args, done.stderr))
        return done.stdout + done.stderr

    def write_research(self):
        facts = [
            {"id": "f01", "claim": "Starship flight 12 flew", "value": 12, "unit": "flights", "as_of": RECENT,
             "source": "https://example.com/flight-12", "locator": "launch record", "primary": True, "brief": True, "hook": True},
            {"id": "f02", "claim": "Falcon 9 flew 165 times this year", "value": 165, "unit": "launches", "as_of": RECENT,
             "source": "https://example.com/falcon-count", "locator": "table 1", "primary": True, "brief": True},
        ]
        (self.folder / "facts.json").write_text(json.dumps({"facts": facts, "names": ["Falcon 9"]}))
        checks = [{"id": f["id"], "verdict": "verified", "value": f["value"], "as_of": f["as_of"], "source": f["source"]} for f in facts]
        tree = {"nodes": [{"id": "steel", "name": "Stainless alloy", "kind": "capability", "owners": ["tesla", "spacex"], "status": "shipped", "facts": ["f01"]}], "edges": []}
        (self.folder / "tree.json").write_text(json.dumps(tree))
        (self.folder / "factcheck.json").write_text(json.dumps({"checks": checks, "statuses": [{"node": "steel", "status": "shipped", "verdict": "verified"}]}))
        (self.folder / "factcheck.md").write_text("FACTCHECK: ALL-VERIFIED\n\n## Summary\n- all good\n")

    def write_chapter(self, name, beats):
        """A chapter of about 330 words: the given (narration, fact ids) beats, then figure-free filler."""
        rows = [("Starship flight 12 flew on Thursday.", "f01")] if name.startswith("01") else []
        rows += beats + [(FILLER, "")] * (25 - len(beats))
        table = ["| # | VO | facts | on-screen |", "|---|---|---|---|"]
        table += ['| %d | "%s" | %s | |' % (i + 1, said, ids) for i, (said, ids) in enumerate(rows)]
        folder = self.video / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SCRIPT.md").write_text("# %s\n\n## Beats\n\n%s\n" % (name, "\n".join(table)))

    def accept_review(self):
        (self.folder / "script-review.md").write_text("SCRIPT-REVIEW: ACCEPT\n\n## Summary\n- fine\n")


class ScriptGate(LineCase):
    def test_a_clean_script_with_a_digit_in_a_product_name_passes(self):
        out = self.line("gate", self.id)
        self.assertIn("GATE: PASS", out)

    def test_a_figure_with_no_fact_id_fails_whether_digits_or_words(self):
        self.write_chapter("03-part", [("Tesla delivered 400 cars to one city.", ""), ("Costs fell by half in a year.", "")])
        out = self.line("gate", self.id)
        self.assertIn("GATE: FAIL", out)
        self.assertIn('03-part beat 1 says a figure and names no fact id: "Tesla delivered 400 cars to one city."', out)
        self.assertIn('03-part beat 2 says a figure and names no fact id: "Costs fell by half in a year."', out)

    def test_a_fact_id_that_is_not_verified_in_the_ledger_fails(self):
        self.write_chapter("02-part", [("Starship can carry 150 tonnes to orbit.", "f99")])
        out = self.line("gate", self.id)
        self.assertIn("GATE: FAIL", out)
        self.assertIn("02-part beat 1 names f99, which is not a verified fact in the ledger", out)

    def test_an_advice_phrase_fails_even_with_no_figure(self):
        self.write_chapter("04-part", [("So you should buy the stock while it is cheap.", "")])
        out = self.line("gate", self.id)
        self.assertIn("GATE: FAIL", out)
        self.assertIn('04-part beat 1 says advice ("you should buy")', out)


class Moves(LineCase):
    def test_draw_is_refused_until_levi_approves_the_script(self):
        self.assertIn("GATE: PASS", self.line("gate", self.id))
        self.accept_review()
        out = self.line("update", self.id, "--stage", "draw", "--note", "Drawing.", ok=False)
        self.assertIn("refused: Levi has not approved the script as it is now", out)
        self.line("levi", self.id, "--about", "The script", "--approves", "script", "approved")
        self.assertIn("draw, working, round 1", self.line("update", self.id, "--stage", "draw", "--note", "Drawing."))

    def test_an_approval_stops_counting_once_a_chapter_changes(self):
        self.assertIn("GATE: PASS", self.line("gate", self.id))
        self.accept_review()
        self.line("levi", self.id, "--about", "The script", "--approves", "script", "approved")
        self.write_chapter("02-part", [("Falcon 9 flew 165 times this year.", "f02"), ("The crowd by the fence watches the rocket in silence.", "")])
        out = self.line("update", self.id, "--stage", "draw", "--note", "Drawing.", ok=False)
        self.assertIn("refused: the script gate has not passed on the chapters as they are now", out)


class PackageGate(LineCase):
    def test_a_fact_used_in_the_script_must_have_its_source_in_the_description(self):
        self.assertIn("GATE: PASS", self.line("gate", self.id))
        self.accept_review()
        self.line("levi", self.id, "--about", "The script", "--approves", "script", "approved")
        # Skip the picture stations: the ticket file is the script's state, so a test may set it.
        ticket = json.loads((self.folder / "ticket.json").read_text())
        ticket["stage"] = "package"
        (self.folder / "ticket.json").write_text(json.dumps(ticket))
        package = self.video / "package"
        package.mkdir()
        (package / "thumbnail.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (1280).to_bytes(4, "big") + (720).to_bytes(4, "big"))
        (package / "description.txt").write_text(
            "Why the trees overlap.\n\n0:00 The flight\n2:10 The alloy\n5:00 The case\n\n"
            "Sources:\nhttps://example.com/flight-12\n\nDisclosure: I own Tesla shares. No company paid for this video.\n"
            "This is not financial advice.\n"
        )
        out = self.line("gate", self.id)
        self.assertIn("GATE: FAIL", out)
        self.assertIn("f02 is used in the script, but its source is not in the description: https://example.com/falcon-count", out)
        self.assertNotIn("f01 is used", out)


if __name__ == "__main__":
    unittest.main()
