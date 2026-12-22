import json
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest
from app.api.graph import graph_events
from app.application.graph_events import track_write, emit
from app.application.learning import WorkflowError
from app.models.knowledge import KnowledgeObject
from app.ingestion.ingestion_service import SourceIngestionService
from .test_learning_workflow import service


def snapshot(service, after=None):
    return json.loads(graph_events(after=after, index_engine=service.index).body)


def test_real_write_is_visible_while_blocked_and_finishes_once(service, monkeypatch):
    entered, release = Event(), Event()
    original = service.repo.save
    def blocked(obj):
        entered.set()
        assert release.wait(10)
        return original(obj)
    monkeypatch.setattr(service.repo, 'save', blocked)
    obj = KnowledgeObject(id='concept-writing', type='concept', title='Synthetic')
    with ThreadPoolExecutor() as pool:
        task = pool.submit(service.save_knowledge, obj)
        try:
            assert entered.wait(10)
            during = snapshot(service)  # Late subscriber sees active write, no replay.
            assert during['events'] == []
            assert [w['state'] for w in during['writes']] == ['writing']
            operation = during['writes'][0]['operation_id']
        finally:
            release.set()
        task.result()
    done = snapshot(service, 0)
    assert [w['state'] for w in done['writes']] == ['saved']
    assert done['writes'][0]['operation_id'] == operation
    assert [e['kind'] for e in done['events']] == ['knowledge_write_started', 'knowledge_saved']
    assert service.repo.get(obj.id) is not None


@pytest.mark.parametrize('phase', ['canonical', 'index'])
def test_failure_preserves_partial_commit_and_does_not_leak_errors(service, monkeypatch, phase):
    def fail(*args): raise OSError('private-secret-should-not-be-logged')
    if phase == 'canonical': monkeypatch.setattr(service.repo, 'save', fail)
    else: monkeypatch.setattr(service.index, 'index_object', fail)
    obj = KnowledgeObject(id='concept-failed', type='concept', title='Synthetic')
    with pytest.raises((OSError, WorkflowError)):
        service.save_knowledge(obj)
    data = snapshot(service, 0)
    assert len(data['writes']) == 1
    assert data['writes'][0]['state'] == 'failed'
    assert data['writes'][0]['canonical_saved'] == (phase == 'index')
    assert 'private-secret' not in json.dumps(data)
    assert not any(e['kind'] == 'knowledge_saved' for e in data['events'])


def test_concurrent_writes_reads_and_stale_attempts(service):
    with track_write(service.index, ['a']):
        with track_write(service.index, ['b']):
            assert len(snapshot(service)['writes']) == 2
        data = snapshot(service)
        assert {w['state'] for w in data['writes']} == {'writing', 'saved'}
    emit(service.index, 'search_completed', ['a'])
    emit(service.index, 'mcp_called', ['b'], tool='search_knowledge')
    assert len(snapshot(service)['writes']) == 2
    with closing(service.index.get_connection()) as conn:
        conn.execute("UPDATE activities SET timestamp=datetime('now','-130 seconds')")
        conn.commit()
    assert snapshot(service)['writes'] == []  # Expired terminals, never replay writing.
    emit(service.index, 'knowledge_write_started', ['c'], operation_id='crashed', outcome='in_progress')
    with closing(service.index.get_connection()) as conn:
        conn.execute("UPDATE activities SET timestamp=datetime('now','-130 seconds')")
        conn.commit()
    assert [w['state'] for w in snapshot(service)['writes']] == ['unknown']


def test_ingestion_uses_same_write_lifecycle_but_duplicate_does_not(service, tmp_path):
    ingest = SourceIngestionService(service.repo, service.index, tmp_path/'raw')
    ingest.ingest_bytes('sample.txt', b'A synthetic ingestion test.')
    data = snapshot(service, 0)
    assert [e['kind'] for e in data['events']] == ['knowledge_write_started', 'knowledge_saved']
    assert ingest.ingest_bytes('sample.txt', b'A synthetic ingestion test.')['status'] == 'duplicate'
    assert snapshot(service, data['cursor'])['events'] == []


def test_telemetry_failure_does_not_fail_actual_write(service, monkeypatch):
    def fail(*args, **kwargs): raise OSError('telemetry only')
    monkeypatch.setattr(service.index, 'log_activity', fail)
    # save() covers canonical + index; telemetry is explicitly best effort.
    obj = KnowledgeObject(id='concept-sink-down', type='concept', title='Synthetic')
    service.save(obj)
    assert service.repo.get(obj.id)


def test_raw_failure_reports_failed_without_claiming_markdown_saved(service, tmp_path, monkeypatch):
    ingest = SourceIngestionService(service.repo, service.index, tmp_path/'raw')
    def fail(*args, **kwargs): raise OSError('disk full')
    monkeypatch.setattr(ingest.storage, 'store_raw', fail)
    with pytest.raises(OSError): ingest.ingest_bytes('sample.txt', b'Synthetic raw failure')
    write = snapshot(service)['writes'][0]
    assert write['state'] == 'failed' and write['canonical_saved'] is False


def test_compile_metadata_is_tracked(service):
    from app.application.compilation import CompileService
    from app.providers.mock import MockLLMProvider
    from app.search.engine import SQLiteFTSSearchEngine
    from .test_learning_integration import seed_source
    source = seed_source(service)
    compiler = CompileService(service.repo, service.proposals, MockLLMProvider(), SQLiteFTSSearchEngine(service.index), service.index)
    compiler.compile(source.id)
    write = snapshot(service)['writes'][0]
    assert write['state'] == 'saved' and write['object_ids'] == [source.id]
