from pathlib import Path
from typing import Optional, List
import re
from app.models.proposal import ProposalObject

class ProposalRepository:
    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir) / "proposals"
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def save(self, prop: ProposalObject) -> Path:
        target_path = self.root_dir / f"{prop.id}.md"
        metadata = prop.model_dump(exclude={"body"})
        metadata['candidate_data'].pop('body', None)
        import yaml
        yaml_dump = yaml.dump(metadata, sort_keys=False, allow_unicode=True).strip()
        content = f"---\n{yaml_dump}\n---\n\n{prop.body.strip()}\n"
        import os, tempfile
        fd, name = tempfile.mkstemp(dir=self.root_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, target_path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        return target_path

    def get(self, id: str) -> Optional[ProposalObject]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", id):
            return None
        target_path = self.root_dir / f"{id}.md"
        if not target_path.is_file():
            return None
        import frontmatter
        post = frontmatter.loads(target_path.read_text(encoding="utf-8"))
        metadata = dict(post.metadata)
        return ProposalObject(**metadata, body=post.content)

    def list_all(self, source_id: Optional[str] = None) -> List[ProposalObject]:
        results = []
        for file in self.root_dir.glob("*.md"):
            try:
                import frontmatter
                post = frontmatter.loads(file.read_text(encoding="utf-8"))
                metadata = dict(post.metadata)
                prop = ProposalObject(**metadata, body=post.content)
                if source_id and prop.source_id != source_id:
                    continue
                results.append(prop)
            except Exception:
                continue
        return results

    def delete(self, id: str):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", id):
            return None
        target_path = self.root_dir / f"{id}.md"
        if target_path.exists():
            target_path.unlink()
