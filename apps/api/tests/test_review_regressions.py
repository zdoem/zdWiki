"""Regressions from the workflow review; all writes use isolated vaults."""
import pytest
from fastapi.testclient import TestClient

from app.application.learning import WorkflowError, revision
from app.models.knowledge import KnowledgeObject, VerificationStatus
from .test_learning_workflow import service, setup_loop, verify


def proposal(service, verified=True):
    setup_loop(service)
    if verified:
        verify(service)
    return service.propose('loop-demo', dict(title='Lesson', summary='Original body', actor='agent'))


def test_api_cannot_overwrite_loop_or_select_another_objects_path(service):
    from app.main import app
    from app.api.loops import get_learning_service
    setup_loop(service)
    loop = service.get_loop('loop-demo')
    before = (service.repo.root_dir / loop.file_path).read_bytes()
    app.dependency_overrides[get_learning_service] = lambda: service
    try:
        with TestClient(app, base_url='http://localhost:3000', client=('127.0.0.1', 12345), headers={'Origin': 'http://localhost:3000'}) as client:
            response = client.post('/api/knowledge', json=dict(
                id=loop.id, type='concept', title='Bypass', file_path=loop.file_path))
            assert response.status_code == 409
            response = client.post('/api/knowledge', json=dict(
                id='concept-safe', type='concept', title='Safe', file_path=loop.file_path))
            assert response.status_code == 200
            saved = service.repo.get('concept-safe')
            assert saved.file_path == 'wiki/concepts/concept-safe.md'
            response = client.post('/api/knowledge', json=dict(
                id=saved.id, type='concept', title='Updated', file_path='raw/overwrite.md'))
            assert response.status_code == 200
            assert service.repo.get(saved.id).file_path == saved.file_path
            response = client.post('/api/knowledge', json=dict(
                id=saved.id, type='analysis', title='Changed type'))
            assert response.status_code == 409
        assert (service.repo.root_dir / loop.file_path).read_bytes() == before
        assert not (service.repo.root_dir / 'raw/overwrite.md').exists()
    finally:
        app.dependency_overrides.pop(get_learning_service, None)


@pytest.mark.parametrize('legacy_pending', [False, True])
def test_applied_proposal_cannot_be_rejected_and_retries_index(service, monkeypatch, legacy_pending):
    p = proposal(service)
    index = service.index.index_object
    def fail(*args, **kwargs):
        raise OSError('Index unavailable')
    monkeypatch.setattr(service.index, 'index_object', fail)
    with pytest.raises(WorkflowError) as error:
        service.approve(p['proposal_id'], dict(actor='reviewer'))
    assert error.value.status == 503
    prop = service.proposals.get(p['proposal_id'])
    assert prop.status == 'applying'
    if legacy_pending:
        prop.status = 'pending'
        service.proposals.save(prop)
    applied = service.repo.get(p['draft_id'])
    before = (service.repo.root_dir / applied.file_path).read_bytes()
    with pytest.raises(WorkflowError, match='already applied'):
        service.reject(prop.id, dict(actor='reviewer'))
    # Repeated index failure must never make the intent look completed.
    with pytest.raises(WorkflowError):
        service.approve(prop.id, dict(actor='reviewer'))
    assert service.proposals.get(prop.id).status != 'approved'
    monkeypatch.setattr(service.index, 'index_object', index)
    for _ in range(2):
        assert service.approve(prop.id, dict(actor='reviewer'))['object_id'] == applied.id
    assert service.proposals.get(prop.id).status == 'approved'
    assert (service.repo.root_dir / applied.file_path).read_bytes() == before
    with service.index.get_connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM objects WHERE id=?', (applied.id,)).fetchone()[0] == 1


def test_reject_blocked_even_if_applied_content_was_later_edited(service, monkeypatch):
    p = proposal(service)
    save = service.proposals.save
    def fail_completion(prop):
        if prop.status == 'approved':
            raise OSError('Interrupted')
        return save(prop)
    monkeypatch.setattr(service.proposals, 'save', fail_completion)
    with pytest.raises(OSError):
        service.approve(p['proposal_id'], dict(actor='reviewer'))
    monkeypatch.setattr(service.proposals, 'save', save)
    applied = service.repo.get(p['draft_id'])
    applied.body = 'Subsequent human edit'
    service.save(applied)
    with pytest.raises(WorkflowError, match='already applied'):
        service.reject(p['proposal_id'], {})
    with pytest.raises(WorkflowError, match='reconcile'):
        service.approve(p['proposal_id'], dict(actor='reviewer'))
    assert service.repo.get(applied.id).body == applied.body


def test_intent_without_canonical_write_can_be_retried(service, monkeypatch):
    p = proposal(service)
    save = service.repo.save
    def fail(*args):
        raise OSError('Disk unavailable')
    monkeypatch.setattr(service.repo, 'save', fail)
    with pytest.raises(OSError):
        service.approve(p['proposal_id'], dict(actor='reviewer'))
    assert service.proposals.get(p['proposal_id']).status == 'applying'
    assert not service.repo.exists(p['draft_id'])
    monkeypatch.setattr(service.repo, 'save', save)
    service.approve(p['proposal_id'], dict(actor='reviewer'))
    assert service.proposals.get(p['proposal_id']).status == 'approved'


@pytest.mark.parametrize('verified', [False, True])
def test_markdown_proposal_edit_is_canonical_and_invalidates_verification(service, verified):
    p = proposal(service, verified)
    path = service.proposals.root_dir / (p['proposal_id'] + '.md')
    import frontmatter
    post = frontmatter.loads(path.read_text(encoding='utf-8'))
    assert 'body' not in post['candidate_data']
    # Reproduce legacy files containing a stale duplicate in frontmatter.
    post['candidate_data']['body'] = 'Original body'
    post.content = 'Human reviewed replacement'
    path.write_text(frontmatter.dumps(post), encoding='utf-8')
    prop = service.proposals.get(p['proposal_id'])
    assert prop.to_candidate().body == prop.body == post.content
    if verified:
        with pytest.raises(WorkflowError, match='lacks verification'):
            service.approve(prop.id, dict(actor='reviewer'))
        assert not service.repo.exists(p['draft_id'])
    else:
        service.approve(prop.id, dict(actor='reviewer'))
        assert service.repo.get(p['draft_id']).body == post.content
        assert 'body' not in frontmatter.loads(path.read_text(encoding='utf-8'))['candidate_data']


@pytest.mark.parametrize('result,column', [('success', 'verified_use_count'), ('failure', 'failure_use_count')])
def test_reuse_counts_only_current_knowledge_revision(service, result, column):
    p = proposal(service)
    service.approve(p['proposal_id'], dict(actor='reviewer'))
    target = service.repo.get(p['draft_id'])
    service.reuse('loop-demo', dict(event_id='reuse-1', knowledge_id=target.id,
        knowledge_revision=revision(target), result=result, evidence='Original revision exercised', actor='tester'))
    def count():
        conn = service.index.get_connection()
        try:
            return conn.execute(f'SELECT {column} FROM objects WHERE id=?', (target.id,)).fetchone()[0]
        finally:
            conn.close()
    assert count() == 1
    target.title = 'Changed knowledge revision'
    target.verification_status = VerificationStatus.UNVERIFIED
    service.save_knowledge(target)
    assert count() == 0
    service.index.rebuild_index(service.repo)
    assert count() == 0
    assert len(service.get_loop('loop-demo').workflow['reuse']) == 1


def test_source_link_index_failure_recovers_before_completion(service, monkeypatch):
    from .test_learning_integration import seed_source
    from app.models.proposal import ProposalObject
    source = seed_source(service)
    candidate = KnowledgeObject(id='concept-new', type='concept', title='New', body='Content')
    prop = ProposalObject.from_candidate(candidate, source_id=source.id, action='UPDATE',
        source_revision=revision(source), target_revision=None)
    service.proposals.save(prop)
    index = service.index.index_object
    def fail_source(obj, *args, **kwargs):
        if obj.id == source.id:
            raise OSError('Source index failure')
        return index(obj, *args, **kwargs)
    monkeypatch.setattr(service.index, 'index_object', fail_source)
    for _ in range(2):
        with pytest.raises(WorkflowError):
            service.approve(prop.id, dict(actor='reviewer'))
        assert service.proposals.get(prop.id).status == 'applying'
    monkeypatch.setattr(service.index, 'index_object', index)
    service.approve(prop.id, dict(actor='reviewer'))
    assert service.proposals.get(prop.id).status == 'approved'
    assert service.repo.get(source.id).knowledge_objects == [candidate.id]
