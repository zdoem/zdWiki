from app.config import settings
from app.core.repository import MarkdownKnowledgeRepository
from app.core.proposals import ProposalRepository
from app.index.sqlite_engine import SQLiteIndexEngine
from app.application.learning import LearningService

def learning_service():
    return LearningService(MarkdownKnowledgeRepository(settings.knowledge_dir),
        SQLiteIndexEngine(settings.db_path), ProposalRepository(settings.knowledge_dir))

def compile_service():
    from app.application.compilation import CompileService
    from app.providers import get_llm_provider
    from app.search.engine import SQLiteFTSSearchEngine
    index = SQLiteIndexEngine(settings.db_path)
    return CompileService(MarkdownKnowledgeRepository(settings.knowledge_dir),ProposalRepository(settings.knowledge_dir),
        get_llm_provider(),SQLiteFTSSearchEngine(index),index)

def status_counts():
    """Use the same index as REST stats. A standalone CLI may have no index."""
    from collections import Counter
    counts = SQLiteIndexEngine.read_type_counts(settings.db_path) if settings.db_path.is_file() else None
    if counts is None:
        repo = MarkdownKnowledgeRepository(settings.knowledge_dir)
        return Counter(obj.type.value for obj in repo.list_all()), False
    return counts, True
