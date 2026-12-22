import hashlib
import json
import pytest
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app


@pytest.fixture
def remote(tmp_path, monkeypatch):
    tokens = {'reader': 'r'*48, 'writer': 'w'*48, 'admin': 'a'*48}
    file = tmp_path/'tokens.json'
    file.write_text(json.dumps({'tokens': [dict(id=name, role=role, kind=kind,
        sha256=hashlib.sha256(tokens[name].encode()).hexdigest()) for name,role,kind in
        [('reader','read','agent'), ('writer','write','agent'), ('admin','admin','human')]]}))
    monkeypatch.setattr(settings, 'tokens_file', str(file))
    monkeypatch.setattr(settings, 'auth_required', True)
    monkeypatch.setattr(settings, 'cookie_secure', False)
    monkeypatch.setattr(settings, 'allowed_hosts', ['testserver'])
    monkeypatch.setattr(settings, 'allowed_origins', ['http://testserver'])
    with TestClient(app) as client:
        yield client, tokens


def headers(token):
    return {'Authorization': 'Bearer '+token, 'Accept':'application/json, text/event-stream'}


def rpc(client, token, method, params=None, path='/mcp'):
    return client.post(path, headers=headers(token), json={'jsonrpc':'2.0','id':1,'method':method,'params':params or {}})


def test_auth_transport_and_discovery(remote):
    client, tokens = remote
    assert client.get('/ready').status_code == 200
    for method in ('get','post','delete'):
        assert getattr(client,method)('/mcp').status_code == 401
    assert client.post('/mcp', headers=headers('bad')).status_code == 401
    assert client.post('/mcp', headers={**headers(tokens['reader']), 'Origin':'https://evil.example'}).status_code == 403
    assert client.get('/api/knowledge').status_code == 401
    assert client.get('/api/knowledge', headers=headers(tokens['reader'])).status_code == 200
    for path in ('/mcp', '/mcp/'):
        response = rpc(client,tokens['reader'],'initialize', {'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'pytest','version':'1'}}, path)
        assert response.status_code == 200, response.text
        assert response.json()['result']['serverInfo']['name'] == 'zdwiki-mcp'
    response = rpc(client,tokens['reader'],'tools/list')
    assert response.status_code == 200, response.text
    tools = {t['name'] for t in response.json()['result']['tools']}
    assert 'search_knowledge' in tools and 'start_loop' not in tools
    assert 'start_loop' in {t['name'] for t in rpc(client,tokens['writer'],'tools/list').json()['result']['tools']}
    # A writer's discovery must not change a subsequent reader's permissions.
    result = rpc(client,tokens['reader'],'tools/call', {'name':'start_loop','arguments':{'title':'Denied','goal':'Denied'}}).json()
    assert result['result']['isError']
    for method in ('resources/list','prompts/list'):
        assert 'result' in rpc(client,tokens['reader'],method).json()
    result = rpc(client,tokens['reader'],'tools/call', {'name':'zdwiki_status','arguments':{}}).json()
    assert not result['result'].get('isError'), result
    assert rpc(client,tokens['writer'],'tools/call', {'name':'learning_operation','arguments':{'operation':'approve','id':'prop-x','data':{'actor':'spoof'}}}).json()['result']['isError']


def test_permissions_and_actor_cannot_be_spoofed(remote):
    client, tokens = remote
    assert client.post('/api/loops', headers=headers(tokens['reader']), json={}).status_code == 403
    assert client.post('/api/proposals/x/approve', headers=headers(tokens['writer']), json={}).status_code == 403
    assert client.post('/api/sources/proposals/x/approve', headers=headers(tokens['writer']), json={}).status_code == 403
    result = rpc(client,tokens['writer'],'tools/call', {'name':'start_loop','arguments':{'title':'Remote','goal':'Exercise auth'}}).json()['result']
    loop = json.loads(result['content'][0]['text'])['loop_id']
    response = rpc(client,tokens['writer'],'tools/call', {'name':'learning_operation','arguments':{'id':loop,'operation':'reflections', 'data':{'actor':'spoof','actor_kind':'human','status':'suggestion','cause':'Hypothesis'}}}).json()
    assert not response['result']['isError'], response
    data = client.get('/api/knowledge/'+loop, headers=headers(tokens['reader'])).json()
    record = data['workflow']['reflections'][-1]
    assert record['actor'] == 'writer' and record['actor_kind'] == 'agent'
    response = rpc(client,tokens['writer'],'tools/call', {'name':'learning_operation','arguments':{'id':loop,'operation':'reflections', 'data':{'actor':'spoof','actor_kind':'human','status':'skipped'}}}).json()
    assert response['result']['isError']
    assert rpc(client,tokens['reader'],'tools/call', {'name':'zdwiki_status','arguments':{'project_file':'/etc/passwd'}}).json()['result']['isError']


def test_browser_cookie_csrf_and_token_revocation(remote):
    client, tokens = remote
    response = client.post('/auth/login', data={'token':tokens['admin']}, headers={'Origin':'http://testserver'}, follow_redirects=False)
    assert response.status_code == 303
    assert 'HttpOnly' in response.headers['set-cookie']
    assert client.get('/api/knowledge').status_code == 200
    assert client.post('/api/index/rebuild').status_code == 403
    assert client.post('/mcp', json={}).status_code == 401  # MCP never accepts browser cookies.
    from pathlib import Path
    file = Path(settings.tokens_file)
    data = json.loads(file.read_text())
    data['tokens'] = [r for r in data['tokens'] if r['id'] != 'admin']
    file.write_text(json.dumps(data))
    assert client.get('/api/knowledge').status_code == 401


def test_remote_disabled_without_tokens(monkeypatch):
    monkeypatch.setattr(settings,'tokens_file','')
    monkeypatch.setattr(settings,'auth_required',False)
    with TestClient(app) as client:
        assert client.post('/mcp').status_code == 404


def test_required_auth_fails_closed(monkeypatch):
    monkeypatch.setattr(settings,'tokens_file','')
    monkeypatch.setattr(settings,'auth_required',True)
    with pytest.raises(ValueError, match='TOKENS_FILE'):
        with TestClient(app):
            pass
