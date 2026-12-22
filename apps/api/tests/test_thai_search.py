"""Thai search against real FTS5, including existing database upgrades."""

import sqlite3
import json
from contextlib import closing

import pytest

from app.core.repository import MarkdownKnowledgeRepository
from app.core.search_text import search_tokens
from app.index.schema import FTS_DDL
from app.index.sqlite_engine import SQLiteIndexEngine
from app.models.knowledge import KnowledgeObject, KnowledgeType
from app.search.engine import SQLiteFTSSearchEngine, sanitize_fts_query


@pytest.fixture
def engines(tmp_path):
    index = SQLiteIndexEngine(tmp_path / "index.db")
    return index, SQLiteFTSSearchEngine(index)


def concept(id="concept-thai", **fields):
    return KnowledgeObject(id=id, type=KnowledgeType.CONCEPT, **fields)


def ids(search, query):
    return {item.id for item in search.search(query, expand_relations=False).results}


@pytest.mark.parametrize("word", ["ความรู้", "ผู้ใช้", "สิทธิ์", "บัญชี", "น้ำ", "ผึ้ง", "ป่า", "ป้า"])
def test_query_preserves_all_thai_codepoints(word):
    assert "".join(search_tokens(word)) == word
    assert sanitize_fts_query(word) == f'"{word}"*'


@pytest.mark.parametrize("field", ["title", "aliases", "summary", "body", "tags", "domains"])
def test_each_index_field_segments_thai(engines, field):
    index, search = engines
    fields = {"title": "Example"}
    text = "ระบบจัดการความรู้"
    fields[field] = [text] if field in ("aliases", "tags", "domains") else text
    index.index_object(concept(**fields))
    assert ids(search, "ความรู้") == {"concept-thai"}


@pytest.mark.parametrize("left,right", [("ป่า", "ป้า"), ("น้ำ", "นำ"), ("ผี", "ผึ้ง"), ("สิทธิ์", "สี")])
def test_fts_does_not_collapse_vowels_or_tones(engines, left, right):
    index, search = engines
    index.index_object(concept("concept-left", title=left))
    index.index_object(concept("concept-right", title=right))
    assert ids(search, left) == {"concept-left"}
    assert ids(search, right) == {"concept-right"}
    with closing(index.get_connection()) as conn:
        conn.execute("CREATE VIRTUAL TABLE temp.terms USING fts5vocab(main, objects_fts, row)")
        terms = {row[0] for row in conn.execute("SELECT term FROM temp.terms")}
    assert {left, right} <= terms


@pytest.mark.parametrize("query", [
    "ผู้ใช้", "สิทธิ์", "ความรู้", "FastAPI", "JWT", "ผู้ใช้FastAPI",
    "สิทธิ์ JWT", "ระบบจัดการความรู้FastAPI", "fastapi ผู้ใช้", "Fast", "run",
    '"ผู้ใช้" OR (JWT*)', 'ผู้ใช้"; DROP TABLE objects; --',
])
def test_mixed_thai_english_and_safe_queries(engines, query):
    index, search = engines
    index.index_object(concept(
        title="ระบบจัดการความรู้FastAPI",
        body="กำหนดสิทธิ์ผู้ใช้JWTและ running services",
    ))
    index.index_object(concept("concept-unrelated", title="Oceanography"))
    assert ids(search, query) == {"concept-thai"}


def test_incremental_update_and_markdown_rebuild_preserve_original(tmp_path, engines):
    index, search = engines
    repo = MarkdownKnowledgeRepository(tmp_path / "knowledge")
    obj = concept(title="ระบบจัดการความรู้", body="ผู้ใช้ FastAPI จัดการสิทธิ์และบัญชี\n\nน้ำ ผึ้ง ป่า ป้า")
    path = repo.save(obj)
    original = path.read_bytes()
    index.rebuild_index(repo)
    assert ids(search, "ความรู้") == {obj.id}
    result = search.search("ผู้ใช้", expand_relations=False).results[0]
    assert result.title == obj.title
    assert repo.get(obj.id).body == obj.body
    assert path.read_bytes() == original

    obj.body = "รถไฟ"
    index.index_object(obj)
    assert ids(search, "ผู้ใช้") == set()
    assert ids(search, "รถไฟ") == {obj.id}
    # SQLite is disposable: rebuilding restores the unchanged canonical body.
    index.rebuild_index(repo)
    assert ids(search, "ผู้ใช้") == {obj.id}
    assert ids(search, "รถไฟ") == set()
    assert path.read_bytes() == original


def legacy_database(index):
    index.index_object(concept(title="ระบบจัดการความรู้", body="กำหนดสิทธิ์ผู้ใช้FastAPI"))
    with closing(index.get_connection()) as conn, conn:
        conn.execute("UPDATE objects SET retrieval_count = 7")
        conn.execute("DELETE FROM search_index_metadata")
        conn.execute("DROP TABLE objects_fts")
        conn.execute(FTS_DDL.replace("porter unicode61 categories 'L* N* Co M*'", "porter unicode61"))
        conn.execute(
            "INSERT INTO objects_fts VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("concept-thai", "ระบบจัดการความรู้", "", "", "กำหนดสิทธิ์ผู้ใช้FastAPI", "", ""),
        )


def test_legacy_migration_and_reopening_are_searchable(engines):
    index, _ = engines
    legacy_database(index)
    for attempt in range(2):
        upgraded = SQLiteIndexEngine(index.db_path)
        with closing(upgraded.get_connection()) as conn:
            assert conn.execute("SELECT retrieval_count FROM objects").fetchone()[0] == 7 + attempt * 4
        search = SQLiteFTSSearchEngine(upgraded)
        for query in ("ความรู้", "สิทธิ์", "ผู้ใช้", "FastAPI"):
            assert ids(search, query) == {"concept-thai"}
        with closing(upgraded.get_connection()) as conn:
            assert conn.execute("SELECT retrieval_count FROM objects").fetchone()[0] == 11 + attempt * 4
            assert conn.execute("SELECT count(*) FROM objects_fts").fetchone()[0] == 1
            assert conn.execute("SELECT raw_content FROM objects").fetchone()[0] == "กำหนดสิทธิ์ผู้ใช้FastAPI"


def test_failed_migration_rolls_back_and_can_retry(engines, monkeypatch):
    index, _ = engines
    legacy_database(index)
    with closing(index.get_connection()) as conn:
        original_sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='objects_fts'").fetchone()[0]

    def fail(*args):
        raise RuntimeError("simulated tokenizer failure")

    with monkeypatch.context() as patch:
        patch.setattr(SQLiteIndexEngine, "_insert_search_row", staticmethod(fail))
        with pytest.raises(RuntimeError, match="simulated tokenizer failure"):
            SQLiteIndexEngine(index.db_path)
    with closing(sqlite3.connect(index.db_path)) as conn:
        assert conn.execute("SELECT sql FROM sqlite_master WHERE name='objects_fts'").fetchone()[0] == original_sql
        assert conn.execute("SELECT title FROM objects_fts").fetchone()[0] == "ระบบจัดการความรู้"
        assert conn.execute("SELECT count(*) FROM search_index_metadata").fetchone()[0] == 0
    search = SQLiteFTSSearchEngine(SQLiteIndexEngine(index.db_path))
    assert ids(search, "ความรู้") == {"concept-thai"}


def test_rest_and_mcp_use_the_same_thai_search(engines, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.deps import get_search_engine
    from app.api.search import router
    from app.config import settings
    from app.mcp.tools import handle_search_knowledge

    index, search = engines
    obj = concept(title="ระบบจัดการความรู้FastAPI", summary="กำหนดสิทธิ์ผู้ใช้JWT")
    index.index_object(obj)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_search_engine] = lambda: search
    monkeypatch.setattr(settings, "db_path_rel", str(index.db_path))
    with TestClient(app) as client:
        for query in ("ความรู้", "ผู้ใช้", "สิทธิ์JWT", "FastAPI ผู้ใช้"):
            get_response = client.get("/search", params={"q": query})
            post_response = client.post("/search", json={"query": query})
            mcp_response = handle_search_knowledge({"query": query})
            assert get_response.status_code == post_response.status_code == 200
            assert not mcp_response.isError
            for data in (get_response.json(), post_response.json(), json.loads(mcp_response.content[0].text)):
                assert data["query"] == query
                assert data["results"][0]["id"] == obj.id
                assert data["results"][0]["title"] == obj.title
