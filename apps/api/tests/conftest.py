"""Isolate even legacy tests that use global settings from the real vault."""
import os
import sys
import shutil
import tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'apps/api'))
# Keep the handle alive for the session and clean private copies on normal exit.
_session_dir = tempfile.TemporaryDirectory(prefix='zdwiki-tests-', ignore_cleanup_errors=True)
TEST_ROOT = Path(_session_dir.name)
shutil.copytree(ROOT/'knowledge', TEST_ROOT/'knowledge')
os.environ['ZDWIKI_KNOWLEDGE_DIR'] = str(TEST_ROOT/'knowledge')
os.environ['ZDWIKI_RAW_DIR'] = str(TEST_ROOT/'knowledge/raw')
os.environ['ZDWIKI_DB_PATH'] = str(TEST_ROOT/'index.db')
os.environ['GEMINI_API_KEY'] = ''
os.environ['GEMINI_API_KEY_FILE'] = ''
os.environ['ZDWIKI_AUTH_REQUIRED'] = 'false'
os.environ['ZDWIKI_WEB_ACCESS_MODE'] = 'authenticated'
os.environ['ZDWIKI_TOKENS_FILE'] = ''
from app.core.repository import MarkdownKnowledgeRepository
from app.index.sqlite_engine import SQLiteIndexEngine
SQLiteIndexEngine(TEST_ROOT/'index.db').rebuild_index(MarkdownKnowledgeRepository(TEST_ROOT/'knowledge'))
