import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vault


def test_round_trip_and_no_overwrite(tmp_path):
    source = tmp_path / "source"
    for name in ["raw/ไทย.bin", "wiki/one.md", "proposals/a.json", "sources/file.md"]:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode() + b"\x00\xff")
    stream = io.BytesIO()
    vault.pack(source, stream)
    dest = tmp_path / "restored"
    vault.restore(dest, stream)
    for f in source.rglob("*"):
        if f.is_file():
            assert f.read_bytes() == (dest / f.relative_to(source)).read_bytes()
    original = dest / "raw/ไทย.bin"
    original.write_bytes(b"preserve")
    with pytest.raises(ValueError, match="empty"):
        vault.restore(dest, stream)
    assert original.read_bytes() == b"preserve"


@pytest.mark.parametrize("name", ["../escape", "/absolute", "C:/escape", "raw\\escape", "wiki/bad.md"])
def test_invalid_archive_leaves_no_files(tmp_path, name):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        checksum = hashlib.sha256(b"original").hexdigest()
        archive.writestr("knowledge/" + name, b"changed" if name == "wiki/bad.md" else b"original")
        archive.writestr("manifest.json", json.dumps({"format": 1, "sha256": {name: checksum}}))
    with pytest.raises(ValueError):
        vault.restore(tmp_path / "target", stream)
    assert not list(tmp_path.iterdir())


def test_existing_backup_preserved(tmp_path, monkeypatch):
    backup = tmp_path / "private.zdwiki.zip"
    backup.write_bytes(b"original")
    monkeypatch.setattr(sys, "argv", ["vault", "backup", str(backup), "--directory", str(tmp_path / "vault")])
    with pytest.raises(FileExistsError):
        vault.main()
    assert backup.read_bytes() == b"original"


def test_backup_restarts_api_on_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(vault.subprocess, "check_output", lambda cmd: b"api-container")
    def run(cmd, **kw):
        calls.append(cmd)
        if "run" in cmd:
            raise OSError("disk full")
    monkeypatch.setattr(vault.subprocess, "run", run)
    with pytest.raises(OSError):
        vault.compose_transfer("test", "backup", io.BytesIO())
    assert "stop" in calls[0] and "up" in calls[-1] and "--wait" in calls[-1]
