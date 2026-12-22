"""Local-owner boundary, automatic browser session and remote auth regressions."""
import hashlib
import json

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from app.config import Settings
from app.security import AccessMiddleware, LOCAL_COOKIE, identity


@pytest.fixture
def boundary(tmp_path):
    file = tmp_path / 'tokens.json'
    file.write_text(json.dumps({'tokens': [dict(id='reader', role='read', kind='agent',
        sha256=hashlib.sha256(b'read-token').hexdigest())]}))
    config = Settings(auth_required=True, tokens_file=str(file), local_web_access=True,
        allowed_hosts=['localhost', '127.0.0.1', '192.0.2.2', 'wiki.example'],
        allowed_origins=['http://localhost:3000', 'http://localhost:8000', 'https://wiki.example'])
    app = FastAPI()
    app.add_middleware(AccessMiddleware, config=config)

    @app.api_route('/api/knowledge', methods=['GET', 'POST', 'DELETE'])
    def endpoint(request: Request):
        p = identity.get()
        return dict(actor=p.id, role=p.role, kind=p.kind)

    @app.post('/mcp')
    def mcp():
        return {'actor': identity.get().id}

    return app, config


def client(app, host='localhost', peer='127.0.0.1'):
    return TestClient(app, base_url=f'http://{host}:8000', client=(peer, 43210))


def test_local_read_write_and_actor(boundary):
    app, _ = boundary
    with client(app) as c:
        assert c.get('/api/knowledge').json() == dict(actor='localhost', role='admin', kind='human')
        assert c.post('/api/knowledge', headers={'Origin': 'http://localhost:3000'}).status_code == 200
        assert c.post('/api/knowledge').status_code in (401, 403)
        assert c.post('/mcp').status_code == 401


@pytest.mark.parametrize('host,peer,headers', [
    ('127.0.0.1', '127.0.0.1', {}),
    ('192.0.2.2', '127.0.0.1', {}),
    ('wiki.example', '127.0.0.1', {}),
    ('localhost', '192.0.2.50', {}),
    ('localhost', '192.0.2.50', {'X-Forwarded-For': '127.0.0.1'}),
    ('localhost', '127.0.0.1', {'Forwarded': 'for=127.0.0.1;host=localhost'}),
    ('localhost', '127.0.0.1', {'X-Forwarded-Host': 'localhost:3000'}),
    ('localhost', '127.0.0.1', {'Origin': 'https://wiki.example'}),
    ('localhost', '127.0.0.1', {'Sec-Fetch-Site': 'cross-site'}),
])
def test_no_host_proxy_or_cross_site_bypass(boundary, host, peer, headers):
    app, _ = boundary
    with client(app, host, peer) as c:
        assert c.get('/api/knowledge', headers=headers).status_code in (401, 403)
        h = {'Origin': 'http://localhost:3000', **headers}
        assert c.post('/auth/local-session', headers=h).status_code == 403


def test_explicit_credentials_are_never_upgraded(boundary):
    app, _ = boundary
    with client(app) as c:
        assert c.get('/api/knowledge', headers={'Authorization': 'Bearer invalid'}).status_code == 401
        h = {'Authorization': 'Bearer read-token', 'Origin': 'http://localhost:3000'}
        assert c.get('/api/knowledge', headers=h).json()['role'] == 'read'
        assert c.post('/api/knowledge', headers=h).status_code == 403
        assert c.post('/auth/local-session', headers=h).status_code == 403
        assert c.post('/mcp', headers=h).json()['actor'] == 'reader'
    with client(app, 'wiki.example', '192.0.2.50') as c:
        assert c.get('/api/knowledge', headers={'Authorization': 'Bearer read-token'}).status_code == 200


def test_automatic_session_proxy_csrf_expiry_and_mcp(boundary, monkeypatch):
    app, config = boundary
    with client(app) as c:
        r = c.post('/auth/local-session', headers={'Origin': 'http://localhost:3000'})
        assert r.status_code == 204
        assert r.headers['access-control-allow-origin'] == 'http://localhost:3000'
        assert 'HttpOnly' in r.headers['set-cookie'] and 'SameSite=strict' in r.headers['set-cookie']
        cookie = c.cookies.get(LOCAL_COOKIE)
    # Model Next.js rewriting Host to its internal API URL.
    with client(app, '127.0.0.1') as proxy:
        h = {'Cookie': f'{LOCAL_COOKIE}={cookie}', 'X-Forwarded-Host': 'localhost:3000'}
        assert proxy.get('/api/knowledge', headers=h).status_code == 200
        assert proxy.post('/api/knowledge', headers=h).status_code == 403
        assert proxy.post('/api/knowledge', headers={**h, 'Origin': 'http://localhost:3000'}).status_code == 200
        assert proxy.post('/mcp', headers=h).status_code == 401
        assert proxy.get('/api/knowledge', headers={**h, 'X-Forwarded-Host': 'wiki.example'}).status_code == 401
        assert proxy.get('/api/knowledge', headers={**h, 'Cookie': f'{LOCAL_COOKIE}={cookie}tampered'}).status_code == 401
        monkeypatch.setattr('app.security.time.time', lambda: 10**12)
        assert proxy.get('/api/knowledge', headers=h).status_code == 401


def test_disabled_and_no_token_modes_fail_closed_remotely(boundary):
    app, config = boundary
    config.local_web_access = False
    with client(app) as c:
        assert c.get('/api/knowledge').status_code == 401
        assert c.post('/auth/local-session', headers={'Origin': 'http://localhost:3000'}).status_code == 403
    config.local_web_access = True
    config.auth_required = False
    config.tokens_file = ''
    with client(app, 'wiki.example', '192.0.2.50') as c:
        assert c.get('/api/knowledge').status_code == 401
        assert c.post('/mcp').status_code == 404
    with client(app, peer='::1') as c:
        assert c.get('/api/knowledge').status_code == 200


def test_actual_repository_roundtrip_isolated(tmp_path, monkeypatch):
    from app.main import app
    from app.config import settings
    from app.api.deps import get_repository, get_index_engine
    from app.api.loops import get_learning_service
    from app.core.repository import MarkdownKnowledgeRepository
    from app.index.sqlite_engine import SQLiteIndexEngine
    from app.application.learning import LearningService
    from app.core.proposals import ProposalRepository
    repo = MarkdownKnowledgeRepository(tmp_path / 'knowledge')
    index = SQLiteIndexEngine(tmp_path / 'index.db')
    monkeypatch.setattr(settings, 'local_web_access', True)
    monkeypatch.setattr(settings, 'allowed_hosts', ['localhost'])
    monkeypatch.setattr(settings, 'allowed_origins', ['http://localhost:3000'])
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_index_engine] = lambda: index
    app.dependency_overrides[get_learning_service] = lambda: LearningService(repo, index, ProposalRepository(tmp_path / 'knowledge'))
    try:
        with client(app) as c:
            h = {'Origin': 'http://localhost:3000'}
            obj = dict(id='concept-local-auth', type='concept', title='ทดสอบ localhost', body='ภาษาไทย English')
            r = c.post('/api/knowledge', json=obj, headers=h)
            assert r.status_code == 200, r.text
            obj['body'] = 'แก้ไข business logic ภาษาไทย'
            assert c.post('/api/knowledge', json=obj, headers=h).status_code == 200
            got = c.get('/api/knowledge/' + obj['id']).json()
            assert got['body'] == obj['body']
            assert got['provenance'][-1]['actor'] == 'localhost'
            assert got['provenance'][-1]['actor_kind'] == 'human'
    finally:
        app.dependency_overrides.clear()
