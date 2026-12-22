import pytest
from app.application.learning import LearningService, WorkflowError, revision, has_verification
from app.core.repository import MarkdownKnowledgeRepository
from app.core.proposals import ProposalRepository
from app.index.sqlite_engine import SQLiteIndexEngine

@pytest.fixture
def service(tmp_path):
    return LearningService(MarkdownKnowledgeRepository(tmp_path/'knowledge'), SQLiteIndexEngine(tmp_path/'index.db'), ProposalRepository(tmp_path/'knowledge'))

def setup_loop(s):
    s.create('loop-demo', 'Demo', 'Works')

def verify(s):
    s.test('loop-demo',dict(command='pytest',evidence='1 passed',result='passed',actor='tester'))
    return s.verify('loop-demo',dict(method='automated_test',work_kind='code',actor='tester',acceptance_criteria=['Works'],outcomes=[dict(criterion='Works',result='passed')],evidence='1 passed'))

def test_gate_revision_roundtrip(service):
    setup_loop(service)
    with pytest.raises(WorkflowError): service.stage('loop-demo',dict(stage='verify'))
    verify(service)
    assert service.get_loop('loop-demo').status=='verified'
    assert has_verification(service.get_loop('loop-demo'))
    service.reflect('loop-demo',dict(status='skipped',actor='user',actor_kind='human'))
    assert has_verification(service.get_loop('loop-demo'))
    service.stage('loop-demo',dict(stage='implement'))
    assert not has_verification(service.get_loop('loop-demo'))

def test_proposal_before_and_after_gate(service):
    setup_loop(service)
    p=service.propose('loop-demo',dict(title='ภาษาไทย',summary='Lesson',actor='agent'))
    assert 'verification_status: unverified' in p['draft_markdown']
    verify(service)
    p=service.propose('loop-demo',dict(title='ภาษาไทย',summary='Lesson',actor='agent'))
    service.approve(p['proposal_id'],dict(actor='reviewer',actor_kind='human'))
    obj=service.repo.get(p['draft_id'])
    assert obj.verification_status=='verified'
    assert has_verification(obj)
    assert service.approve(p['proposal_id'],dict(actor='reviewer'))['object_id']==obj.id

def test_reflection_history(service):
    setup_loop(service)
    with pytest.raises(WorkflowError): service.reflect('loop-demo',dict(actor='agent',status='submitted'))
    service.reflect('loop-demo',dict(actor='agent',status='suggestion',cause='Maybe'))
    service.reflect('loop-demo',dict(actor='user',actor_kind='human',status='draft',cause='My cause'))
    assert len(service.get_loop('loop-demo').workflow['reflections'])==2

def test_analysis_review(service):
    setup_loop(service)
    service.verify('loop-demo',dict(method='review',work_kind='analysis',actor='reviewer',acceptance_criteria=['Fits'],outcomes=[dict(criterion='Fits',result='passed')],review_method='Compare spec',references=['source-spec'],limitations='No runtime test',evidence='Section 2 comparison'))
    assert has_verification(service.get_loop('loop-demo'))
