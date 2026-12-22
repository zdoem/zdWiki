"""Offline zdWiki vault backup, verification and empty-volume restore (Python 3.10+)."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

MANIFEST = "manifest.json"
BLOCK = 1024 * 1024


def digest(stream, target=None):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(BLOCK), b""):
        h.update(block)
        if target is not None:
            target.write(block)
    return h.hexdigest()


def safe_name(name):
    parts = name.split("/")
    if ("\\" in name or ":" in name or "\x00" in name or
            any(part in ("", ".", "..") or part.endswith((" ", ".")) or
                PureWindowsPath(part).is_reserved() for part in parts)):
        raise ValueError("Unsafe archive path")
    return name


def pack(root, output):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected a vault directory")
    hashes = {}
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob("*")):
            if path.is_symlink():
                raise ValueError("Vault contains a symbolic link")
            if path.is_dir():
                continue
            if not path.is_file():
                raise ValueError("Unsupported file type")
            name = safe_name(path.relative_to(root).as_posix())
            with path.open("rb") as src, archive.open("knowledge/" + name, "w", force_zip64=True) as dst:
                hashes[name] = digest(src, dst)
        if not hashes:
            raise ValueError("Refusing to back up an empty vault")
        archive.writestr(MANIFEST, json.dumps({"format": 1, "sha256": hashes}))


def verify(archive):
    entries = archive.infolist()
    names = {item.filename for item in entries}
    if MANIFEST not in names or len(entries) != len(names):
        raise ValueError("Missing manifest or duplicate entries")
    manifest = json.loads(archive.read(MANIFEST))
    hashes = manifest["sha256"]
    if manifest["format"] != 1 or not isinstance(hashes, dict) or not hashes:
        raise ValueError("Unsupported or empty manifest")
    if names != {MANIFEST} | {"knowledge/" + safe_name(n) for n in hashes}:
        raise ValueError("Manifest does not match archive")
    for name, expected in hashes.items():
        item = archive.getinfo("knowledge/" + name)
        if stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG):
            raise ValueError("Unsupported archive entry")
        with archive.open(item) as src:
            if digest(src) != expected:
                raise ValueError("SHA-256 mismatch")
    return hashes


def restore(root, source):
    with zipfile.ZipFile(source) as archive:
        hashes = verify(archive)
        root.mkdir(parents=True, exist_ok=True)
        if root.is_symlink() or any(root.iterdir()):
            raise ValueError("Restore requires an empty destination")
        for name, expected in hashes.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open("knowledge/" + name) as src, path.open("xb") as dst:
                if digest(src, dst) != expected:
                    raise ValueError("Restore checksum mismatch")
            with path.open("rb") as written:
                if digest(written) != expected:
                    raise ValueError("Restored file failed readback")
    print(f"Restored and verified {len(hashes)} files")


def volume_worker(action):
    # Run inside the API image under its normal UID. No host bind or root required.
    root = Path("/data/knowledge")
    if action == "backup":
        pack(root, sys.stdout.buffer)
    else:
        with tempfile.TemporaryFile() as data:
            shutil.copyfileobj(sys.stdin.buffer, data)
            data.seek(0)
            restore(root, data)


def compose_transfer(project, action, stream):
    directory = Path(__file__).resolve().parent
    compose = ["docker", "compose", "-p", project, "--env-file", str(directory / ".env"),
               "-f", str(directory / "compose.deploy.yml")]
    running = subprocess.check_output(compose + ["ps", "--status", "running", "-q", "api"]).strip()
    if action == "restore" and running:
        raise ValueError("Stop API before restore")
    if action == "backup" and not running:
        raise ValueError("Expected a running API. Check project name")
    worker = compose + ["run", "--rm", "--no-deps", "-T", "api", "python", "-c",
                        Path(__file__).read_text(encoding="utf-8"), "--worker", action]
    if running:
        subprocess.run(compose + ["stop", "api"], check=True)
    try:
        if action == "backup":
            subprocess.run(worker, stdout=stream, check=True)
        else:
            subprocess.run(worker, stdin=stream, check=True)
    finally:
        if running:
            subprocess.run(compose + ["up", "-d", "--no-deps", "--wait", "api"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "verify", "restore"])
    parser.add_argument("archive", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--directory", type=Path, help="Offline knowledge directory")
    group.add_argument("--project", help="Docker Compose project, e.g. zdwiki")
    args = parser.parse_args()
    if args.action != "verify" and not (args.directory or args.project):
        parser.error("Specify --directory or --project")
    path = args.archive
    if args.action == "backup":
        if args.directory and path.resolve().is_relative_to(args.directory.resolve()):
            parser.error("Archive must be outside the vault")
        path.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation protects existing archives. Publish only verified bytes.
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".zdwiki.zip.part", delete=False) as out:
            tmp = Path(out.name)
        try:
            if path.exists():
                raise FileExistsError(path)
            with tmp.open("wb") as out:
                if args.directory:
                    pack(args.directory, out)
                else:
                    compose_transfer(args.project, "backup", out)
                out.flush()
                os.fsync(out.fileno())
            with zipfile.ZipFile(tmp) as archive:
                verify(archive)
            os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    elif args.action == "restore":
        with path.open("rb") as source:
            if args.directory:
                restore(args.directory, source)
            else:
                with zipfile.ZipFile(source) as archive:
                    verify(archive)
                source.seek(0)
                compose_transfer(args.project, "restore", source)
        return
    with zipfile.ZipFile(path) as archive:
        print(f"Verified {len(verify(archive))} files")
    with path.open("rb") as source:
        print(f"SHA256 {digest(source)}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        volume_worker(sys.argv[2])
    else:
        main()
