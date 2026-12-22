from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional, Dict
import os
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()

from app.models.knowledge import KnowledgeObject, KnowledgeType, ObjectSummary, TYPE_DIR_MAP
from app.core.parser import parse_knowledge_object, serialize_knowledge_object, ParseError, ValidationError

class KnowledgeRepository(ABC):
    def transaction(self):
        return nullcontext()

    @abstractmethod
    def get(self, id: str) -> Optional[KnowledgeObject]:
        pass

    @abstractmethod
    def get_by_path(self, rel_path: str) -> Optional[KnowledgeObject]:
        pass

    @abstractmethod
    def list_all(
        self,
        type_filter: Optional[KnowledgeType] = None,
        domain_filter: Optional[str] = None,
        tag_filter: Optional[str] = None
    ) -> List[KnowledgeObject]:
        pass

    @abstractmethod
    def save(self, obj: KnowledgeObject) -> Path:
        pass

    @abstractmethod
    def delete(self, id: str) -> bool:
        pass

    @abstractmethod
    def exists(self, id: str) -> bool:
        pass

    @abstractmethod
    def find_relations(self, id: str) -> Dict[str, List[str]]:
        pass

    @abstractmethod
    def find_backlinks(self, id: str) -> List[Dict[str, str]]:
        pass

class MarkdownKnowledgeRepository(KnowledgeRepository):
    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir)
        self._ensure_directories()
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(str(self.root_dir.resolve()), threading.RLock())
        self._local = threading.local()

    def _ensure_directories(self):
        for sub_dir in TYPE_DIR_MAP.values():
            (self.root_dir / sub_dir).mkdir(parents=True, exist_ok=True)
        (self.root_dir / "raw").mkdir(parents=True, exist_ok=True)
        (self.root_dir / "indexes").mkdir(parents=True, exist_ok=True)

    @contextmanager
    def transaction(self):
        """Serialize read-modify-write workflows across threads and local processes."""
        with self._lock:
            if getattr(self._local, "depth", 0):
                self._local.depth += 1
                try:
                    yield
                finally:
                    self._local.depth -= 1
                return
            handle = (self.root_dir / "indexes" / ".workflow.lock").open("a+b")
            handle.seek(0, 2)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            deadline = time.monotonic() + 10
            acquired = False
            try:
                while not acquired:
                    try:
                        handle.seek(0)
                        if os.name == "nt":
                            import msvcrt
                            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        acquired = True
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Knowledge workflow is busy; retry shortly")
                        time.sleep(0.05)
                self._local.depth = 1
                yield
            finally:
                self._local.depth = 0
                if acquired:
                    handle.seek(0)
                    if os.name == "nt":
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                handle.close()

    def _get_target_path(self, obj: KnowledgeObject) -> Path:
        relative = obj.file_path or f"{TYPE_DIR_MAP.get(obj.type, 'wiki/concepts')}/{obj.id}.md"
        target = (self.root_dir / relative).resolve()
        root = self.root_dir.resolve()
        if not target.is_relative_to(root) or target.relative_to(root).parts[0] not in ("wiki", "sources"):
            raise ValueError("Canonical writes must remain inside wiki/ or sources/")
        return target

    def get(self, id: str) -> Optional[KnowledgeObject]:
        # Search across all markdown files
        for md_file in self.root_dir.glob("**/*.md"):
            rel = md_file.relative_to(self.root_dir).as_posix()
            if not rel.startswith(("wiki/", "sources/")):
                continue
            if md_file.name.startswith("."):
                continue
            try:
                content = md_file.read_text(encoding="utf-8")
                rel_path = str(md_file.relative_to(self.root_dir)).replace("\\", "/")
                obj = parse_knowledge_object(content, file_path=rel_path)
                if obj.id == id:
                    return obj
            except Exception:
                continue
        return None

    def get_by_path(self, rel_path: str) -> Optional[KnowledgeObject]:
        target = self.root_dir / rel_path
        if not target.is_file():
            return None
        content = target.read_text(encoding="utf-8")
        clean_rel = str(target.relative_to(self.root_dir)).replace("\\", "/")
        return parse_knowledge_object(content, file_path=clean_rel)

    def list_all(
        self,
        type_filter: Optional[KnowledgeType] = None,
        domain_filter: Optional[str] = None,
        tag_filter: Optional[str] = None
    ) -> List[KnowledgeObject]:
        objects: List[KnowledgeObject] = []
        for md_file in self.root_dir.glob("**/*.md"):
            # skip hidden or index log files if not in wiki or sources
            rel = str(md_file.relative_to(self.root_dir)).replace("\\", "/")
            if not (rel.startswith("wiki/") or rel.startswith("sources/")):
                continue
            try:
                content = md_file.read_text(encoding="utf-8")
                obj = parse_knowledge_object(content, file_path=rel)
                if type_filter and obj.type != type_filter:
                    continue
                if domain_filter and domain_filter not in obj.domains:
                    continue
                if tag_filter and tag_filter not in obj.tags:
                    continue
                objects.append(obj)
            except Exception:
                continue
        return objects

    def save(self, obj: KnowledgeObject) -> Path:
        target_path = self._get_target_path(obj)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        content = serialize_knowledge_object(obj)
        fd, name = tempfile.mkstemp(dir=target_path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, target_path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        obj.file_path = str(target_path.relative_to(self.root_dir)).replace("\\", "/")
        return target_path

    def delete(self, id: str) -> bool:
        obj = self.get(id)
        if not obj or not obj.file_path:
            return False
        target_path = self.root_dir / obj.file_path
        if target_path.exists():
            target_path.unlink()
            return True
        return False

    def exists(self, id: str) -> bool:
        return self.get(id) is not None

    def find_relations(self, id: str) -> Dict[str, List[str]]:
        obj = self.get(id)
        if not obj:
            return {}
        return obj.relations

    def find_backlinks(self, id: str) -> List[Dict[str, str]]:
        backlinks: List[Dict[str, str]] = []
        all_objs = self.list_all()
        for candidate in all_objs:
            if candidate.id == id:
                continue
            for rel_type, targets in candidate.relations.items():
                if id in targets:
                    backlinks.append({
                        "id": candidate.id,
                        "source_id": candidate.id,
                        "title": candidate.title,
                        "type": candidate.type.value,
                        "relation": rel_type,
                        "relation_type": rel_type
                    })
        return backlinks
