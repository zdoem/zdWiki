"""Best-effort, disposable telemetry. Never store query text, arguments or secrets."""
from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4
from typing import Protocol
import json
import logging

channel = ContextVar('graph_event_channel', default='application')

class ActivitySink(Protocol):
    def log_activity(self, activity_type, target_id=None, details=None): ...

def emit(index: ActivitySink, kind: str, ids=(), *, tool=None, outcome='success', operation_id=None, canonical_saved=None):
    try:
        payload = {'kind': kind, 'channel': channel.get(), 'object_ids': list(dict.fromkeys(ids))[:20], 'outcome': outcome}
        if tool:
            payload['tool'] = tool
        if operation_id:
            payload['operation_id'] = operation_id
        if canonical_saved is not None:
            payload['canonical_saved'] = canonical_saved
        index.log_activity('graph_event', details=json.dumps(payload))
    except Exception:
        # Telemetry must not turn a committed write or successful search into a failure.
        logging.getLogger(__name__).warning('Live graph event could not be recorded')


@dataclass
class WriteProgress:
    canonical_saved: bool = False


@contextmanager
def track_write(index: ActivitySink, ids):
    """One actual persistence attempt, including derived work; never log exception text."""
    operation_id = uuid4().hex
    progress = WriteProgress()
    emit(index, 'knowledge_write_started', ids, outcome='in_progress', operation_id=operation_id)
    try:
        yield progress
    except BaseException:
        emit(index, 'knowledge_write_failed', ids, outcome='failed', operation_id=operation_id,
             canonical_saved=progress.canonical_saved)
        raise
    else:
        emit(index, 'knowledge_saved', ids, operation_id=operation_id, canonical_saved=progress.canonical_saved)
