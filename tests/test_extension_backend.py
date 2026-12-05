import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import auth
from app.agent.runner import manager
from app.main import app
from app.storage import database as db
from conftest import PROFILE
from test_workflows import use_model, call, wait_job


async def next_action(client, client_id):
    async with asyncio.timeout(3):
        while True:
            actions = (await client.get(f'/browser/{client_id}/requests')).json()
            if actions:
                return actions[0]
            await asyncio.sleep(0.01)


async def finish_action(client, client_id, action, result):
    path = f'/browser/requests/{action["id"]}'
    assert (await client.post(f'{path}/claim', json={'client_id': client_id})).json()['claimed']
    response = await client.post(f'{path}/result', json={'client_id': client_id, 'success': True, 'result': result})
    assert response.json()['status'] == 'completed'


async def test_graph_reads_selected_browser_via_authenticated_bridge(client, monkeypatch):
    client_id = str(uuid4())
    model = use_model(monkeypatch, [call('read_page', {}, '1'), AIMessage(content='A real page summary.')])
    task_id = (await client.post('/command', json={'command': 'Read this page', 'client_id': client_id})).json()['task_id']
    action = await next_action(client, client_id)
    assert action['action'] == 'read_page'
    assert (await client.get(f'/browser/{uuid4()}/requests')).json() == []
    assert not (await client.post(f'/browser/requests/{action["id"]}/claim', json={'client_id': str(uuid4())})).json()['claimed']
    await finish_action(client, client_id, action, {'url': 'https://example.com', 'text': 'Selected tab content'})
    await wait_job()
    assert (await db.get_task(task_id)).status == 'completed'
    assert any('Selected tab content' in str(message.content) for message in model.seen[-1])


async def test_extension_form_mapping_returns_a_field_plan_without_server_browser(client, monkeypatch):
    await client.post('/user/profile', json=PROFILE)
    client_id = str(uuid4())
    use_model(monkeypatch, [call('fill_profile_form', {}, '1'), AIMessage(content='Ready for manual review.')])
    task_id = (await client.post('/command', json={'command': 'Fill this form', 'client_id': client_id})).json()['task_id']
    inspect = await next_action(client, client_id)
    assert inspect['action'] == 'inspect_form'
    await finish_action(client, client_id, inspect, {'url': 'https://example.com/form', 'revision': 'page-1',
        'fields': [{'id': 'name', 'label': 'Full name', 'type': 'text'}]})
    fill = await next_action(client, client_id)
    assert fill['action'] == 'fill_fields'
    assert fill['payload']['answers'] == [{'id': 'name', 'value': PROFILE['name']}]
    await finish_action(client, client_id, fill, {'fields': [{'id': 'name', 'label': 'Full name', 'success': True}], 'submitted': False})
    await wait_job()
    assert (await db.get_task(task_id)).status == 'completed'


async def test_http_access_key_protects_profiles_and_commands(client, monkeypatch):
    monkeypatch.setenv('AGENT_ACCESS_KEY', 'test-access-key-' + 'x' * 32)
    assert (await client.get('/health')).status_code == 200
    assert (await client.get('/tasks')).status_code == 401
    assert (await client.post('/command', json={'command': 'Hello'})).status_code == 401
    headers = {'Authorization': 'Bearer test-access-key-' + 'x' * 32}
    assert (await client.get('/tasks', headers=headers)).status_code == 200
    assert (await client.get('/tasks', headers={'Authorization': 'Bearer wrong'})).status_code == 401


def test_websocket_ticket_is_bound_to_task_and_used_only_once(isolated_db, monkeypatch):
    key = 'test-access-key-' + 'x' * 32
    monkeypatch.setenv('AGENT_ACCESS_KEY', key)
    with TestClient(app) as client:
        async def seed():
            task = await db.create_task('A completed task')
            await db.update_task_status(task.task_id, 'completed')
            return task.task_id
        task_id = client.portal.call(seed)
        ticket = client.post('/auth/socket-ticket', headers={'Authorization': f'Bearer {key}'}, json={'task_id': task_id}).json()['ticket']
        with client.websocket_connect(f'/ws/{task_id}?ticket={ticket}') as ws:
            assert ws.receive_json()['type'] == 'status'
            assert ws.receive_json()['type'] == 'done'
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f'/ws/{task_id}?ticket={ticket}'):
                pass
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f'/ws/{task_id}'):
                pass


def test_hosted_startup_rejects_an_unprotected_backend(monkeypatch):
    monkeypatch.delenv('AGENT_ACCESS_KEY', raising=False)
    monkeypatch.setattr(auth, 'settings', SimpleNamespace(mode='extension'))
    with pytest.raises(RuntimeError, match='at least 32'):
        auth.validate_hosted_settings()


async def test_google_callback_rejects_missing_or_replayed_state(client):
    assert (await client.get('/auth/google/callback?state=missing&code=example')).status_code == 400
    assert (await client.get('/auth/google/status')).json() == {'email': False, 'calendar': False}


async def test_remote_missing_form_answer_resumes_without_waiting_for_http_reply(client, monkeypatch):
    from app.services import extension_forms
    from app.services.form_filling.models import FieldPlan, FieldSource
    await client.post('/user/profile', json=PROFILE)
    monkeypatch.setattr(extension_forms, 'map_fields_to_profile', lambda fields, *args: ([
        FieldPlan(fields[0], PROFILE['name'], FieldSource.PROFILE), FieldPlan(fields[1], None, FieldSource.MISSING)], []))
    monkeypatch.setattr(extension_forms, 'match_reply_to_fields', lambda *args: {'sport': 'Football'})
    client_id = str(uuid4())
    use_model(monkeypatch, [call('fill_profile_form', {}, '1'), AIMessage(content='Ready for review.')])
    task_id = (await client.post('/command', json={'command': 'Fill my form', 'client_id': client_id})).json()['task_id']
    inspect = await next_action(client, client_id)
    await finish_action(client, client_id, inspect, {'url': 'https://example.com/form', 'revision': 'page-1',
        'fields': [{'id': 'name', 'label': 'Full name', 'type': 'text'}, {'id': 'sport', 'label': 'Favourite sport', 'type': 'text'}]})
    fill = await next_action(client, client_id)
    await finish_action(client, client_id, fill, {'fields': [{'id': 'name', 'success': True}]})
    await wait_job()
    assert (await db.get_task(task_id)).status == 'awaiting_input'
    async with asyncio.timeout(1):
        response = await client.post(f'/tasks/{task_id}/reply', json={'message': 'Football'})
    assert response.status_code == 200
    fill = await next_action(client, client_id)
    assert fill['payload']['answers'] == [{'id': 'sport', 'value': 'Football'}]
    await finish_action(client, client_id, fill, {'fields': [{'id': 'sport', 'success': True}]})
    await wait_job()
    assert (await db.get_task(task_id)).status == 'completed'
    assert (await db.get_learned_fields())['favourite sport'] == 'Football'


async def test_hosted_google_oauth_uses_https_callback_and_pkce(client, monkeypatch, tmp_path):
    from app.api import google_accounts
    from urllib.parse import parse_qs, urlparse
    monkeypatch.setenv('GOOGLE_CLIENT_ID', 'example-client-id')
    monkeypatch.setenv('GOOGLE_CLIENT_SECRET', 'example-client-secret')
    monkeypatch.setattr(google_accounts, 'settings', SimpleNamespace(public_base_url='https://assistant.example', credentials_dir=tmp_path))
    response = await client.post('/auth/google/email/start')
    assert response.status_code == 200
    url = response.json()['url']
    query = parse_qs(urlparse(url).query)
    assert query['redirect_uri'] == ['https://assistant.example/auth/google/callback']
    assert query['code_challenge_method'] == ['S256']
    assert 'example-client-secret' not in url
    state = query['state'][0]
    cancelled = await client.get('/auth/google/callback', params={'state': state, 'error': 'access_denied'})
    assert cancelled.status_code == 400
    replayed = await client.get('/auth/google/callback', params={'state': state, 'code': 'never-used'})
    assert replayed.status_code == 400
    assert 'expired' in replayed.json()['detail']
