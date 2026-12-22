"""Canonical learning workflow. Adapters inject repositories and derived index."""
import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import uuid4
from functools import wraps
from app.core.repository import KnowledgeRepository
from app.models.knowledge import KnowledgeObject, KnowledgeType, VerificationStatus, TYPE_PREFIX_MAP
from app.models.loop import LoopStage
from app.core.parser import serialize_knowledge_object
from app.models.learning import validate_payload


def now():
    return datetime.now(timezone.utc).isoformat()


def revision(obj):
    if obj is None:
        return None
    data = obj.model_dump(mode='json', exclude={'file_path', 'updated_at', 'provenance', 'verifications', 'verification_status', 'status', 'compilation', 'knowledge_objects', 'schema_version'})
    data['body'] = data.get('body', '').strip()
    workflow = data.get('workflow', {})
    data['workflow'] = {k: v for k, v in workflow.items() if k in ('tests', 'criteria', 'work_kind', 'generation')}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class WorkflowError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


class DerivedIndex(Protocol):
    def index_object(self, obj): ...
    def rebuild_index(self, repo): ...
    def refresh_reuse_feedback(self, repo): ...
    def log_activity(self, activity_type, target_id=None, details=None): ...


class ProposalStore(Protocol):
    def save(self, prop): ...
    def get(self, id): ...
    def list_all(self, source_id=None): ...


def required(data, *keys):
    for key in keys:
        if not data.get(key) or not str(data[key]).strip():
            raise WorkflowError(f'{key} is required', 422)
        if key == 'evidence' and str(data[key]).strip().lower().rstrip('.') in {
            'todo', 'tbd', 'pending', 'none', 'n/a', 'placeholder',
            'recorded during loop execution', 'documented during loop execution'
        }:
            raise WorkflowError('Placeholder text is not verification evidence', 422)


def actor(data):
    from app.security import identity
    principal = identity.get()
    if principal:
        data = {**data, 'actor': principal.id, 'actor_kind': principal.kind}
    required(data, 'actor')
    kind = data.get('actor_kind', 'agent')
    if kind not in ('human', 'agent', 'mixed', 'unknown'):
        raise WorkflowError('Invalid actor_kind', 422)
    return {'actor': data['actor'], 'actor_kind': kind, 'timestamp': now()}


def has_verification(obj):
    return any(v.get('revision') == revision(obj) and v.get('result') == 'passed' for v in obj.verifications)


def serialized(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        try:
            with self.repo.transaction():
                return method(self, *args, **kwargs)
        except TimeoutError as exc:
            raise WorkflowError(str(exc), 409) from exc
    return wrapped


class LearningService:
    def __init__(self, repo: KnowledgeRepository, index: DerivedIndex, proposals: ProposalStore):
        self.repo, self.index, self.proposals = repo, index, proposals

    def get_loop(self, id):
        obj = self.repo.get(id)
        if not obj or obj.type != KnowledgeType.ENGINEERING_LOOP:
            raise WorkflowError('Engineering loop not found', 404)
        return obj

    def _index(self, obj):
        try:
            self.index.index_object(obj)
            # Editing either end of a reuse event can invalidate its counters.
            self.index.refresh_reuse_feedback(self.repo)
        except Exception as exc:
            raise WorkflowError('Markdown saved; index failed. Run zdwiki index to recover.', 503) from exc

    def save(self, obj):
        obj.schema_version = 2
        obj.updated_at = now()
        if obj.verification_status == VerificationStatus.VERIFIED and not has_verification(obj):
            obj.verification_status = VerificationStatus.UNVERIFIED
        from app.application.graph_events import track_write
        with track_write(self.index, [obj.id]) as progress:
            self.repo.save(obj)
            progress.canonical_saved = True
            self._index(obj)
        return obj.model_dump(mode='json')

    @serialized
    def save_knowledge(self, obj):
        existing = self.repo.get(obj.id)
        if obj.type == KnowledgeType.ENGINEERING_LOOP or (existing and existing.type == KnowledgeType.ENGINEERING_LOOP):
            raise WorkflowError('Use loop workflow operations')
        if existing and existing.type != obj.type:
            raise WorkflowError('Cannot change knowledge type')
        # Paths and verification records are server-owned, never client-selected.
        obj.file_path = existing.file_path if existing else None
        obj.verifications = existing.verifications if existing else []
        if obj.verification_status == VerificationStatus.VERIFIED and not has_verification(obj):
            raise WorkflowError('No verification evidence for this revision')
        obj.provenance = (existing.provenance if existing else []) + [
            {**actor({'actor': 'unknown', 'actor_kind': 'unknown'}), 'operation': 'edit'}]
        self.save(obj)
        self.index.log_activity('save_knowledge', obj.id, f"Saved object '{obj.title}' ({obj.id})")
        return {'status': 'success', 'id': obj.id, 'file_path': obj.file_path}

    @serialized
    def create(self, id, title, goal, related=None):
        if self.repo.exists(id):
            raise WorkflowError('Loop already exists')
        return self.save(KnowledgeObject(id=id, type=KnowledgeType.ENGINEERING_LOOP, title=title,
            summary=goal, status='in_progress', created_at=now(), relations={'related_to':related} if related else {}, verification_status='unverified',
            workflow={'current_stage': 'goal', 'stages': [], 'generation': 0}, body=f'## Goal\n{goal}'))

    @serialized
    def stage(self, id, data):
        data = validate_payload("stage", data)
        obj = self.get_loop(id)
        stage = data.get('stage')
        if stage not in {s.value for s in LoopStage}:
            raise WorkflowError('Invalid stage', 422)
        status = data.get('status', 'completed')
        if status not in ('completed', 'failed', 'in_progress', 'pending'):
            raise WorkflowError('Use verification operation to verify a loop', 422)
        if stage in ('verify', 'stop') and not has_verification(obj):
            raise WorkflowError('Verification evidence gate has not passed')
        if stage in ('goal', 'context', 'plan', 'implement', 'test', 'diagnose', 'fix', 'retest'):
            obj.workflow['generation'] = obj.workflow.get('generation', 0) + 1
            obj.status = 'failed' if status == 'failed' else 'in_progress'
        elif stage == 'stop':
            obj.status = 'closed'
        obj.workflow['current_stage'] = stage
        obj.workflow.setdefault('stages', []).append({'stage': stage, 'status': status,
            'notes': data.get('note') or data.get('notes', ''), 'evidence': data.get('evidence', ''), 'timestamp': now()})
        result = self.save(obj)
        return {**result, "stage":stage, "stage_status":status, "loop_id":id, "loop_status":obj.status}

    @serialized
    def test(self, id, data):
        data = validate_payload("test", data)
        obj = self.get_loop(id)
        required(data, 'command', 'evidence')
        if data.get('result') not in ('passed', 'failed'):
            raise WorkflowError('result must be passed or failed', 422)
        event = {**actor(data), 'command': data['command'], 'evidence': data['evidence'], 'result': data['result'],
                 'id': uuid4().hex, 'generation': obj.workflow.get('generation', 0)}
        obj.workflow.setdefault('tests', []).append(event)
        obj.workflow['current_stage'] = 'test'
        obj.status = 'in_progress' if data['result'] == 'passed' else 'failed'
        return self.save(obj)

    @serialized
    def verify(self, id, data):
        data = validate_payload("verify", data)
        obj = self.get_loop(id)
        required(data, 'acceptance_criteria', 'evidence', 'method', 'work_kind')
        attribution = actor(data)
        method, kind = data['method'], data['work_kind']
        if kind not in ('code', 'analysis') or method not in ('automated_test', 'review'):
            raise WorkflowError('Invalid verification method or work_kind', 422)
        if kind == 'code' and method != 'automated_test':
            raise WorkflowError('Code requires automated test evidence')
        if method == 'automated_test':
            tests = obj.workflow.get('tests', [])
            if not tests or tests[-1]['result'] != 'passed' or tests[-1]['generation'] != obj.workflow.get('generation', 0):
                raise WorkflowError('Latest test must pass for the current work revision')
        else:
            required(data, 'review_method', 'references', 'limitations')
        outcomes = data.get('outcomes')
        if not isinstance(outcomes, list) or not outcomes or any(not isinstance(x, dict) or not x.get('criterion') or x.get('result') != 'passed' for x in outcomes):
            raise WorkflowError('Every acceptance criterion requires a passed outcome', 422)
        criteria = data['acceptance_criteria']
        criteria = criteria if isinstance(criteria, list) else [criteria]
        if not criteria or any(not c.strip() for c in criteria):
            raise WorkflowError('Acceptance criteria must not be blank',422)
        if set(criteria) != {x['criterion'] for x in outcomes}:
            raise WorkflowError('Outcomes must cover exactly the acceptance criteria', 422)
        obj.schema_version = 2
        obj.workflow.update(criteria=criteria, work_kind=kind, current_stage='verify')
        record = {**attribution, 'method': method, 'result': 'passed', 'criteria': criteria,
                  'outcomes': outcomes, 'evidence': data['evidence'], 'review_method': data.get('review_method'),
                  'references': data.get('references'), 'limitations': data.get('limitations'), 'revision': revision(obj)}
        obj.verifications.append(record)
        obj.status = 'verified'
        obj.verification_status = VerificationStatus.VERIFIED
        return self.save(obj)

    @serialized
    def reflect(self, id, data):
        data = validate_payload("reflect", data)
        obj = self.get_loop(id)
        state = data.get('status', 'draft')
        if state not in ('draft', 'submitted', 'skipped', 'suggestion'):
            raise WorkflowError('Invalid reflection status', 422)
        attribution = actor(data)
        if attribution['actor_kind'] != 'human' and state != 'suggestion':
            raise WorkflowError('Agents may only submit suggestions', 422)
        answers = {k: str(data.get(k, '')) for k in ('cause', 'changed_mind', 'boundaries', 'next_time')}
        if state == 'submitted' and not all(v.strip() for v in answers.values()):
            raise WorkflowError('Complete all four answers or save a draft', 422)
        records = obj.workflow.setdefault('reflections', [])
        records.append({**attribution, 'id': uuid4().hex, 'revision': len(records)+1, 'status': state, **answers})
        return self.save(obj)

    @serialized
    def reuse(self, id, data):
        data = validate_payload("reuse", data)
        obj = self.get_loop(id)
        required(data, 'event_id', 'knowledge_id', 'evidence', 'knowledge_revision')
        target = self.repo.get(data['knowledge_id'])
        if not target or target.type == KnowledgeType.ENGINEERING_LOOP:
            raise WorkflowError('Knowledge not found', 404)
        events = obj.workflow.setdefault('reuse', [])
        payload = {k: data[k] for k in ('event_id','knowledge_id','evidence','knowledge_revision')}
        payload['result'] = data.get('result')
        if payload['result'] not in ('success','failure','inconclusive'):
            raise WorkflowError('Invalid reuse result', 422)
        existing = next((e for e in events if e['event_id'] == data['event_id']), None)
        if existing:
            if any(existing.get(k) != v for k,v in payload.items()):
                raise WorkflowError('Event ID already used with different data')
            return obj.model_dump(mode='json')
        if revision(target) != data['knowledge_revision']:
            raise WorkflowError('Knowledge revision changed')
        if payload['result'] == 'success' and not has_verification(obj):
            raise WorkflowError('Successful reuse requires a verified loop')
        events.append({**payload, **actor(data), 'loop_revision': revision(obj),
                       'verification': obj.verifications[-1] if has_verification(obj) else None})
        return self.save(obj)

    @serialized
    def propose(self, id, data):
        data = validate_payload("propose", data)
        from app.models.proposal import ProposalObject
        obj = self.get_loop(id)
        required(data,'title','summary')
        try:
            kind = KnowledgeType(data.get('type','debug_playbook'))
        except ValueError:
            raise WorkflowError('Invalid lesson type',422)
        if kind in (KnowledgeType.SOURCE, KnowledgeType.ENGINEERING_LOOP):
            raise WorkflowError('Invalid lesson type',422)
        slug = re.sub('[^a-z0-9]+','-',data['title'].lower()).strip('-')[:45] or 'lesson'
        candidate = KnowledgeObject(id=TYPE_PREFIX_MAP[kind]+slug+'-'+uuid4().hex[:8], type=kind,
            title=data['title'], summary=data['summary'], body=data['summary'], domains=[data.get('domain','backend')],
            relations={'derived_from':[id]}, verification_status='unverified', schema_version=2,
            provenance=[{**actor(data), 'operation':'create', 'loop_id':id}])
        if has_verification(obj):
            candidate.evidence=[{'source_id':id,'verification':'verified','note':obj.verifications[-1]['evidence']}]
            candidate.verifications=[{**obj.verifications[-1], 'loop_id':id, 'loop_revision':revision(obj), 'revision':revision(candidate)}]
            candidate.verification_status=VerificationStatus.VERIFIED
        prop = ProposalObject.from_candidate(candidate, source_id=id, action='UPDATE', reason='Lesson from engineering loop',
                source_revision=revision(obj), target_revision=None)
        self.proposals.save(prop)
        return {'status':'proposal_generated','proposal_id':prop.id,'loop_id':id,'draft_id':candidate.id,
                'draft_markdown':serialize_knowledge_object(candidate),'requires_human_approval':True}

    def _link_source(self, prop):
        source = self.repo.get(prop.source_id)
        if source and source.type == KnowledgeType.SOURCE:
            if prop.candidate_id not in source.knowledge_objects:
                source.knowledge_objects.append(prop.candidate_id)
                self.save(source)
            else:
                self._index(source)

    def _applied_object(self, prop):
        applied = self.repo.get(prop.applied_id) if prop.applied_id else None
        if applied and any(p.get('proposal_id') == prop.id for p in applied.provenance):
            return applied
        return None

    def _finish_approval(self, prop, applied):
        # Finish all recoverable derived work before marking the intent complete.
        self._index(applied)
        prop.candidate_id = applied.id
        self._link_source(prop)
        prop.status = 'approved'
        self.proposals.save(prop)
        return {'status': 'success', 'object_id': applied.id}

    @serialized
    def approve(self, id, data):
        data = validate_payload("approve", data)
        prop = self.proposals.get(id)
        if not prop:
            raise WorkflowError('Proposal not found',404)
        if prop.status == 'approved':
            applied = self.repo.get(prop.candidate_id)
            if not applied:
                raise WorkflowError('Approved knowledge no longer exists')
            return self._finish_approval(prop, applied)
        if prop.status not in ('pending', 'applying'):
            raise WorkflowError('Proposal is not pending')
        attribution = actor(data)
        source = self.repo.get(prop.source_id)
        target = self.repo.get(prop.candidate_id)
        applied = self._applied_object(prop)
        if applied:
            if revision(applied) != prop.applied_revision:
                raise WorkflowError('Applied knowledge changed; reconcile the interrupted approval')
            return self._finish_approval(prop, applied)
        if not prop.revision_checked:
            raise WorkflowError('Legacy proposal requires recompilation before approval')
        if revision(source) != prop.source_revision or revision(target) != prop.target_revision:
            raise WorkflowError('Source or target changed; regenerate proposal')
        candidate = prop.to_candidate()
        if prop.action == 'REQUIRE_REVIEW':
            resolution = data.get('resolution')
            if resolution not in ('disputed', 'separate'):
                raise WorkflowError('Choose disputed or separate, or reject this proposal',422)
            if resolution == 'disputed':
                candidate.verification_status=VerificationStatus.DISPUTED
            else:
                required(data,'context')
                candidate.id = TYPE_PREFIX_MAP[candidate.type]+'context-'+uuid4().hex[:12]
                candidate.body = candidate.body.split('## Proposed conflicting claim\n')[-1]
                candidate.body += '\n\n## Applicability\n'+data['context']
                if target:
                    candidate.relations.setdefault('related_to', []).append(target.id)
                candidate.verification_status=VerificationStatus.SOURCE_BACKED
        if candidate.verification_status == VerificationStatus.VERIFIED and not has_verification(candidate):
            raise WorkflowError('Candidate lacks verification for this revision')
        candidate.provenance.append({**attribution,'operation':'approve','proposal_id':id})
        candidate.file_path = target.file_path if target and candidate.id == target.id else None
        # Persist approval intent before the canonical write, enabling interrupted retry.
        candidate.schema_version = 2
        prop.applied_id = candidate.id
        prop.applied_revision = revision(candidate)
        prop.status = 'applying'
        self.proposals.save(prop)
        self.save(candidate)
        return self._finish_approval(prop, candidate)

    @serialized
    def reject(self, id, data):
        prop=self.proposals.get(id)
        if not prop:
            raise WorkflowError('Proposal not found',404)
        if prop.status == 'approved':
            raise WorkflowError('Cannot reject an approved proposal')
        if self._applied_object(prop):
            raise WorkflowError('Proposal already applied; retry approval to recover')
        prop.status='rejected'
        self.proposals.save(prop)
        return {'status':'success'}

    def execute(self, operation, id, data):
        methods={'stage':self.stage,'test-results':self.test,'verification':self.verify,
            'reflections':self.reflect,'reuse':self.reuse,'lesson-proposals':self.propose,
            'approve':self.approve,'reject':self.reject}
        if operation not in methods:
            raise WorkflowError('Unknown workflow operation',404)
        return methods[operation](id,data)
