"""Code, configuration, workflows and documentation name no person (TG6). Where a decision is cited, it
is "the PO", with its date. The guard reads the two forms a citation takes: a name followed by a date
("Name, 22 November 2026") and a name followed by a verb of deciding ("Name approved"). The runs of the
referee, the imported lists and the data are not read: a product or a publisher may carry a name."""

import os
import re
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKIP = ("referee/runs/", "referee/import/", "products/", "publishers/", "tests/test_persons.py")  # this file shows the forms
TEXT = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".sh", ".toml", ".cfg"}

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
GAP = r"[\s#*/\"]+"  # a citation may run over a comment or a docstring line
DATED = re.compile(rf"\b([A-Z][a-z]+),?{GAP}\d{{1,2}}(?:{GAP}and{GAP}\d{{1,2}})?{GAP}(?:{MONTHS}){GAP}\d{{4}}")
DECIDED = re.compile(rf"\b([A-Z][a-z]+){GAP}(?:approved|decided|said|asked|chose|wrote)\b")
WORDS = {"A", "An", "The", "It", "This", "That", "Who", "What", "Which", "Nobody", "Code", "Each", "Every",
         "On", "Since", "Until", "From", "By", "Before", "After", "In", *MONTHS.split("|"),
         "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}


def files(root: Path) -> list[Path]:
    """Every text file under root, without walking into the folders of SKIP or hidden folders."""
    out = []
    for folder, dirs, names in os.walk(root):
        rel = Path(folder).relative_to(root).as_posix() + "/"
        rel = "" if rel == "./" else rel
        dirs[:] = [d for d in dirs if not (rel + d + "/").startswith(SKIP)
                   and (not d.startswith(".") or (rel + d) == ".github")]
        out += [Path(folder) / n for n in names if Path(n).suffix in TEXT and not (rel + n).startswith(SKIP)]
    return sorted(out)


def persons(root: Path = REPO) -> list[str]:
    hits = []
    for path in files(root):
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        for rx in (DATED, DECIDED):
            for m in rx.finditer(text):
                if m.group(1) not in WORDS:
                    line = text.count("\n", 0, m.start()) + 1
                    hits.append(f"{rel}:{line}: {' '.join(m.group(0).split())}")
    return sorted(hits)


class PersonsTest(unittest.TestCase):
    def test_no_person_by_name(self):
        hits = persons()
        self.assertEqual(hits, [], "a person named; cite a decision as 'the PO':\n" + "\n".join(hits))

    def test_the_guard_sees_a_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "tools/x.py").write_text('"""A rule (Alex,\n22 November 2026)."""\n')
            (root / "referee/runs/r").mkdir(parents=True)
            (root / "referee/runs/r/summary.md").write_text("Alex, 22 November 2026 stays in a run\n")
            (root / ".github/workflows").mkdir(parents=True)
            (root / ".github/workflows/w.yml").write_text("# as Alex approved them\n")
            (root / "x.yaml").write_text("# the PO, 22 and 23 November 2026; the agreed model; An approved list\n")
            self.assertEqual(persons(root), [".github/workflows/w.yml:1: Alex approved",
                                             "tools/x.py:1: Alex, 22 November 2026"])


if __name__ == "__main__":
    unittest.main()
