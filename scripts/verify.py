"""Verify the documented model and diagram entry points."""

import json
from pathlib import Path
import platform
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def run(*arguments, capture=False):
    return subprocess.run(arguments, cwd=ROOT, check=True, capture_output=capture,
                          encoding="utf-8").stdout


def main():
    if sys.version_info[:2] != (3, 13):
        sys.exit("Verification requires Python 3.13.")
    print(f"{platform.python_implementation()} {platform.python_version()} on "
          f"{platform.system()} {platform.machine()}", flush=True)
    node = run("node", "--version", capture=True).strip()
    if node != "v24.19.0":
        sys.exit(f"Diagram verification requires Node.js 24.19.0. Found {node}.")
    print(f"Node.js {node}", flush=True)
    python = (sys.executable, "-B")
    run(*python, "-m", "studies", "validate")
    run(*python, "-m", "unittest", "discover", "-s", "tests", "-v")
    run("node", "tools/check-diagrams.mjs")
    package = json.loads((ROOT / "package.json").read_bytes())
    lock = json.loads((ROOT / "package-lock.json").read_bytes())
    if lock["packages"][""]["devDependencies"] != package["devDependencies"]:
        raise ValueError("Diagram tooling differs from the dependency lockfile")
    for name, version in package["devDependencies"].items():
        pinned = lock["packages"][f"node_modules/{name}"]
        installed = json.loads((ROOT / "node_modules" / name / "package.json").read_bytes())
        if pinned["version"] != version or installed["version"] != version or installed["license"] != "MIT":
            raise ValueError(f"Unexpected installed version or license for {name}")
    if not (ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License\n"):
        raise ValueError("Missing project MIT license")
    if not (ROOT / "THIRD_PARTY_NOTICES.md").stat().st_size:
        raise ValueError("Missing third-party notices")
    folder = ROOT / "bin/verification"
    folder.mkdir(parents=True, exist_ok=True)
    for fixture in sorted((ROOT / "scenarios").glob("*.json")):
        raw = run(*python, "-m", "studies", "calculate", fixture.stem, "--json", capture=True)
        document = json.loads(raw)
        if document["id"] != fixture.stem or not document["results"]:
            raise ValueError(f"Missing calculated sizing evidence for {fixture.stem}")
        (folder / f"{fixture.stem}.json").write_text(json.dumps(document, indent=2) + "\n",
                                                  encoding="utf-8", newline="\n")
    print(f"Verified Mermaid {package['devDependencies']['mermaid']} with jsdom "
          f"{package['devDependencies']['jsdom']} and recorded five sizing traces.", flush=True)


if __name__ == "__main__":
    main()
