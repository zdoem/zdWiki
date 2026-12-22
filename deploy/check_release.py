"""Check the Git index before publishing. Add --working-tree to preview pending files."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
# 50 reviewed public sample files from commit 40ab9bc. Changes require a new review.
SAMPLES = "20d0f34388a0538eee779418298bf73546a391dfe1e90bce317dd9382bf46490"
CREDENTIAL = re.compile(
    rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    rb"AIza[\w-]{35}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[\w]{60,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16}|"
    rb"(?i:authorization\s*[:=]\s*bearer\s+[a-z0-9._~-]{30,})"
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def local_secrets():
    values = set()
    for path in (ROOT / ".env", ROOT / "deploy/.env"):
        if path.is_file():
            for line in path.read_bytes().splitlines():
                key, _, value = line.partition(b"=")
                if re.search(rb"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", key.upper()):
                    values.add(value.strip().strip(b"\"'"))
    folder = ROOT / "deploy/secrets"
    for path in [*folder.glob("*.token"), folder / "gemini_api_key"]:
        if path.is_file():
            values.add(path.read_bytes().strip())
    return {v for v in values if len(v) >= 12 and not v.lower().startswith((b"your_", b"replace_"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--working-tree", action="store_true")
    working = parser.parse_args().working_tree
    samples = git("ls-files", "-s", "-z", "--", "knowledge")
    if hashlib.sha256(samples).hexdigest() != SAMPLES:
        raise SystemExit("Public sample set changed. Review the Git index before publication.")
    if working and git("diff", "--name-only", "--", "knowledge"):
        raise SystemExit("Tracked vault files have local edits. Review separately.")
    flags = ["--cached", "--others", "--exclude-standard"] if working else ["--cached"]
    names = git("ls-files", "-z", *flags).decode().split("\0")[:-1]
    secrets = local_secrets()
    blocked = []
    for name in names:
        path = ROOT / name
        parts = set(name.lower().split("/"))
        if (parts & {"secrets", "backups", "var", ".venv", "node_modules"} or
                (path.name.startswith(".env") and path.name != ".env.example") or
                path.suffix.lower() in {".token", ".pem", ".key", ".p12", ".pfx", ".db", ".sqlite", ".sqlite3", ".zip"} or
                path.name in {"tokens.json", "gemini_api_key"} or
                (working and (path.is_symlink() or not path.is_file()))):
            blocked.append(name)
            continue
        data = path.read_bytes() if working else git("show", ":" + name)
        if CREDENTIAL.search(data) or any(value in data for value in secrets):
            blocked.append(name)
    if blocked:
        raise SystemExit("Review sensitive files (contents suppressed): " + ", ".join(blocked))
    print(f"Checked {len(names)} files, public sample set unchanged, no credential matches")


if __name__ == "__main__":
    main()
