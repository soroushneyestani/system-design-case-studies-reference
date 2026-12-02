"""Build and verify a reproducible source ZIP from an exact reviewed Git commit."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, BadZipFile, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
VERSION = "v0.1.0"
NAME = f"system-design-case-studies-{VERSION}-source.zip"
SUMS = "SHA256SUMS.txt"
TIMESTAMP = (1980, 1, 1, 0, 0, 0)
CASES = ("authentication", "feed", "queue", "rate-limiting", "storage")
SOURCE_FILES = {
    ".gitattributes", ".gitignore", ".github/workflows/ci.yml",
    "README.md", "LICENSE", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md",
    "package.json", "package-lock.json",
    "docs/SPEC.md", "docs/ARCHITECTURE.md", "docs/CASE_STUDY_INDEX.md",
    "docs/README.md", "docs/DESIGN_REVIEW_RUBRIC.md", "docs/SIZING_METHODOLOGY.md",
    "docs/VERIFICATION.md",
    "docs/TESTING.md", "docs/SECURITY.md", "docs/LEARNING_FA.md",
    "docs/WEBSITE_EN.md", "docs/WEBSITE_DE.md", "docs/WEBSITE_FA.md",
    "docs/INSTAGRAM_EN.md", "docs/INSTAGRAM_FA.md", "docs/LINKEDIN_DE.md",
    "docs/PORTFOLIO.md", "docs/COVER.md",
    "docs/adr/0001-tooling-and-evidence.md", "docs/adr/0002-storage.md",
    "docs/adr/0003-queue.md", "docs/adr/0004-feed.md",
    "docs/adr/0005-authentication.md", "docs/adr/0006-rate-limiting.md",
    "docs/releases/v0.1.0.md",
    *(f"case-studies/{case}/README.md" for case in CASES),
    *(f"scenarios/{case}.json" for case in CASES),
    "studies/__init__.py", "studies/__main__.py", "studies/documents.py",
    "studies/sizing.py", "tests/test_sizing.py", "tests/test_documents.py",
    "tools/check-diagrams.mjs", "scripts/verify.py", "scripts/verify.ps1",
    "scripts/release_source.py",
}


def git(*args):
    result = subprocess.run(
        ["git", "--no-replace-objects", "-c", f"safe.directory={ROOT.as_posix()}", *args],
        cwd=ROOT, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}, capture_output=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(f"Git {args[0]} failed with exit {result.returncode}")
    return result.stdout


def read_source(commit):
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or (
        git("rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip() != commit
    ):
        raise ValueError("An exact Git commit ID is required")
    tree = {}
    for entry in git("ls-tree", "--full-tree", "-r", "-z", commit).split(b"\0")[:-1]:
        metadata, raw_path = entry.split(b"\t", 1)
        name = raw_path.decode("utf-8")
        mode, kind, oid = metadata.decode("ascii").split()
        if kind != "blob" or mode not in {"100644", "100755"} or name in tree:
            raise ValueError(f"Unexpected tree entry: {name}")
        tree[name] = (int(mode, 8), oid)
    eligible = tree.keys()
    if eligible != SOURCE_FILES:
        difference = ", ".join(sorted(eligible ^ SOURCE_FILES))
        raise ValueError(f"Source inventory mismatch: {difference}")
    return {name: (tree[name][0], git("cat-file", "blob", tree[name][1]))
            for name in sorted(SOURCE_FILES)}


def comment(commit):
    return f"System Design Case Studies {VERSION} source {commit}".encode("ascii")


def checksum_line(digest):
    return f"{digest}  {NAME}\n".encode("ascii")


def build(commit, blobs, destination):
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination) as directory:
        temporary = Path(directory) / NAME
        with ZipFile(temporary, "w", compression=ZIP_STORED) as archive:
            archive.comment = comment(commit)
            for name, (mode, data) in blobs.items():
                member = ZipInfo(name, date_time=TIMESTAMP)
                member.create_system = 3
                member.external_attr = mode << 16
                archive.writestr(member, data)
        checksum = Path(directory) / SUMS
        checksum.write_bytes(checksum_line(sha256(temporary.read_bytes()).hexdigest()))
        temporary.replace(destination / NAME)
        checksum.replace(destination / SUMS)


def verify(commit, blobs, destination):
    path = destination / NAME
    digest = sha256(path.read_bytes()).hexdigest()
    if (destination / SUMS).read_bytes() != checksum_line(digest):
        raise ValueError("Checksum manifest does not describe the ZIP")
    with ZipFile(path) as archive:
        if archive.comment != comment(commit) or archive.namelist() != list(blobs):
            raise ValueError("ZIP commit or inventory mismatch")
        for member in archive.infolist():
            mode, data = blobs[member.filename]
            if (member.external_attr != mode << 16 or member.compress_type != ZIP_STORED
                    or member.date_time != TIMESTAMP or member.create_system != 3
                    or member.extra or member.comment or archive.read(member) != data):
                raise ValueError(f"ZIP member differs from reviewed source: {member.filename}")
    print(f"{NAME}: {len(blobs)} files, source={commit}, SHA-256={digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("commit")
    args = parser.parse_args()
    try:
        source = read_source(args.commit)
        folder = ROOT / "bin/release" / VERSION / args.commit
        if not folder.resolve().is_relative_to(ROOT) or any(
            (folder / name).is_symlink() for name in (NAME, SUMS)
        ):
            raise ValueError("Unexpected archive output location")
        if args.command == "build":
            build(args.commit, source, folder)
        verify(args.commit, source, folder)
    except (OSError, ValueError, BadZipFile) as error:
        parser.exit(2, f"source package: {error}\n")


if __name__ == "__main__":
    main()
