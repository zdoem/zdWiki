import json
from .test_remote_mcp import remote, headers, rpc
from app.application.graph_events import emit
from app.index.sqlite_engine import SQLiteIndexEngine
from app.config import settings

def test_real_save_search_and_mcp_feed(remote):
    client, tokens = remote
    auth = headers(tokens['writer'])
    assert client.get('/api/graph/events').status_code == 401
    initial = client.get('/api/graph/events', headers=auth).json()
    assert initial['events'] == []
    obj = {'id':'concept-live-event-test','type':'concept','title':'ทดสอบ live graph', 'summary':'ค้นหากราฟ Live', 'body':'ข้อมูลทดสอบ synthetic'}
    assert client.post('/api/knowledge', json=obj, headers=auth).status_code == 200
    assert client.get('/api/search', params={'q':'ค้นหากราฟ Live private-query-123'}, headers=auth).status_code == 200
    result = rpc(client, tokens['reader'], 'tools/call', {'name':'search_knowledge','arguments':{'query':'ค้นหากราฟ Live'}}).json()['result']
    assert not result.get('isError')
    response = client.get('/api/graph/events', params={'after':initial['cursor']}, headers=auth)
    events = response.json()['events']
    assert response.headers['cache-control'] == 'no-store'
    assert {'knowledge_saved','search_completed','mcp_called'} <= {e['kind'] for e in events}
    assert any(e['channel']=='mcp' and e['kind']=='search_completed' for e in events)
    assert all('private-query-123' not in json.dumps(e) and tokens['writer'] not in json.dumps(e) for e in events)
    assert any(obj['id'] in e['object_ids'] for e in events if e['kind']=='mcp_called')
    next_page = client.get('/api/graph/events', params={'after':response.json()['cursor']}, headers=auth).json()
    assert next_page['events'] == []
    # A target of the third active event must survive two full batches before it.
    previous_targets = [f'other-{n}' for n in range(40)]
    graph = client.get('/api/graph', params={'center_id':'missing','include_ids':[*previous_targets, obj['id']]}, headers=auth).json()
    assert obj['id'] in [n['id'] for n in graph['nodes']]
    assert client.post('/api/knowledge', json={**obj,'type':'engineering_loop'}, headers=auth).status_code == 409
    assert client.get('/api/graph/events', params={'after':response.json()['cursor']}, headers=auth).json()['events']==[]
    result = rpc(client, tokens['writer'], 'tools/call', {'name':'start_loop','arguments':{'title':'Live write loop','goal':'Synthetic lifecycle check'}}).json()['result']
    assert not result.get('isError')
    writes = client.get('/api/graph/events', headers=auth).json()['writes']
    assert any(w['channel']=='mcp' and w['state']=='saved' and w['canonical_saved'] for w in writes)

def test_bounded_cross_connection_feed_and_fail_open(tmp_path):
    index = SQLiteIndexEngine(tmp_path/'index.db')
    for _ in range(1003): emit(index, 'search_completed', ['a','a'])
    other = SQLiteIndexEngine(tmp_path/'index.db')
    with other.get_connection() as conn:
        rows=conn.execute("SELECT details FROM activities WHERE activity_type='graph_event'").fetchall()
    assert len(rows)==1000
    assert json.loads(rows[0][0])['object_ids']==['a']
    class FailedSink:
        def log_activity(self,*args,**kwargs): raise OSError('unavailable')
    emit(FailedSink(), 'knowledge_saved', ['a'])  # Telemetry failure is non-fatal.
