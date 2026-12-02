"""Verify the correspondence between models, case documents and decisions."""

from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from .sizing import calculate, load


ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "storage": "0002-storage.md",
    "queue": "0003-queue.md",
    "feed": "0004-feed.md",
    "authentication": "0005-authentication.md",
    "rate-limiting": "0006-rate-limiting.md",
}
SECTIONS = (
    "Requirements and scope", "Workload and sizing", "Interfaces and data model",
    "Architecture and flows", "Consistency and scaling", "Failure and recovery",
    "Security and privacy", "Operations and cost", "Alternatives and decisions",
    "Verification and limitations", "Design review", "References",
)
FENCE = re.compile(r"^\x60\x60\x60([^\n]*)\n(.*?)^\x60\x60\x60[ \t]*$", re.M | re.S)
LINK = re.compile(r"\[[^\]\n]+\]\(([^\s)]+)\)")
HEADING = re.compile(r"^#{1,6} (.+)$", re.M)


def _narrative(text):
    return FENCE.sub("", text)


def _sections(text):
    narrative = _narrative(text)
    matches = list(re.finditer(r"^## (.+)$", narrative, re.M))
    if len(matches) != len({heading[1] for heading in matches}):
        raise ValueError("Duplicate section headings")
    return {heading[1]: narrative[heading.end():matches[index + 1].start()
                                  if index + 1 < len(matches) else len(narrative)].strip()
            for index, heading in enumerate(matches)}


def _fragment(path, fragment):
    seen = {}
    for heading in HEADING.findall(_narrative(path.read_text(encoding="utf-8"))):
        slug = re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")
        occurrence = seen.get(slug, 0)
        seen[slug] = occurrence + 1
        if fragment == (f"{slug}-{occurrence}" if occurrence else slug):
            return True
    return False


def validate_links(root, documents):
    root = root.resolve()
    count = 0
    for path in documents:
        path = path.resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"Document lies outside the casebook: {path.name}")
        for href in LINK.findall(_narrative(path.read_text(encoding="utf-8"))):
            target = urlsplit(href)
            if target.scheme == "https" and target.netloc:
                continue
            if target.scheme or target.netloc or target.path.startswith("/"):
                raise ValueError(f"Unsupported link in {path.relative_to(root)}: {href}")
            destination = (path.parent / unquote(target.path)).resolve() if target.path else path
            if not destination.is_relative_to(root) or not destination.exists():
                raise ValueError(f"Broken local link in {path.relative_to(root)}: {href}")
            if target.fragment and (destination.suffix != ".md" or
                                    not _fragment(destination, unquote(target.fragment))):
                raise ValueError(f"Broken anchor in {path.relative_to(root)}: {href}")
            count += 1
    return count


def validate_case(root, case, model):
    if model["id"] != case:
        raise ValueError(f"Scenario ID differs from filename: {case}")
    path = root / "case-studies" / case / "README.md"
    text = path.read_text(encoding="utf-8")
    if not text.startswith(f"# {model['title']}\n"):
        raise ValueError(f"Study title differs from scenario: {case}")
    sections = _sections(text)
    if missing := [name for name in SECTIONS if not sections.get(name)]:
        raise ValueError(f"Missing study sections for {case}: {', '.join(missing)}")
    results = calculate(model)
    links = set(LINK.findall(text))
    adr = CASES[case]
    if not {f"../../scenarios/{case}.json", f"../../docs/adr/{adr}"} <= links:
        raise ValueError(f"Missing scenario or decision reference for {case}")
    decision = (root / "docs/adr" / adr).read_text(encoding="utf-8")
    if f"../../case-studies/{case}/README.md" not in LINK.findall(decision):
        raise ValueError(f"Missing decision backlink for {case}")
    if "|" not in sections["Failure and recovery"]:
        raise ValueError(f"Missing failure matrix in {case}")
    diagrams = [body for lang, body in FENCE.findall(text) if lang.strip() == "mermaid"]
    if (not any(re.search(r"^\s*(flowchart|graph)\b", body, re.M) for body in diagrams)
            or not any(re.search(r"^\s*sequenceDiagram\b", body, re.M) for body in diagrams)):
        raise ValueError(f"Case {case} needs architecture and sequence diagrams")
    return len(results), len(diagrams)


def validate(root=ROOT):
    """Validate all five scenario pairs, the index and local documentation."""
    root = root.resolve()
    fixtures = {item.stem for item in (root / "scenarios").glob("*.json")}
    cases = {item.parent.name for item in (root / "case-studies").glob("*/README.md")}
    if fixtures != CASES.keys() or cases != CASES.keys():
        raise ValueError("Scenario and Markdown inventories must match the five cases")
    index = (root / "docs/CASE_STUDY_INDEX.md").read_text(encoding="utf-8")
    totals = {"cases": len(cases), "calculations": 0, "diagrams": 0, "local_links": 0}
    for case in CASES:
        if f"../case-studies/{case}/README.md" not in LINK.findall(index):
            raise ValueError(f"Case is absent from index: {case}")
        model = load(root / "scenarios" / f"{case}.json")
        formulas, diagrams = validate_case(root, case, model)
        totals["calculations"] += formulas
        totals["diagrams"] += diagrams
    documents = sorted([*root.glob("*.md"), *(root / "docs").rglob("*.md"),
                        *(root / "case-studies").glob("*/README.md")])
    totals["local_links"] = validate_links(root, documents)
    return totals
