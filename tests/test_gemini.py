from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from google.genai import errors
from langchain_core.messages import AIMessage

from app.services import llm
from app.agent.runner import manager
from app.agent.tools import build_tools
from app.agent.runner import Runtime
from test_workflows import use_model, call, wait_job


async def test_json_helpers_use_native_gemini_json_mode(monkeypatch):
    sync = Mock(return_value=SimpleNamespace(text='{"answer":"yes"}'))
    asynchronous = AsyncMock(return_value=SimpleNamespace(text='{"answer":"yes"}'))
    client = SimpleNamespace(models=SimpleNamespace(generate_content=sync),
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=asynchronous)))
    monkeypatch.setattr(llm, 'get_client', lambda: client)
    assert llm.generate_json('Return JSON.', 'Question') == {'answer': 'yes'}
    assert await llm.generate_json_async('Return JSON.', 'Question') == {'answer': 'yes'}
    for fn in [sync, asynchronous]:
        args = fn.call_args.kwargs
        assert args['model'] == llm.settings.model
        assert args['contents'] == 'Question'
        assert args['config'].response_mime_type == 'application/json'
        assert args['config'].max_output_tokens == 4096


async def test_free_quota_error_is_clear_and_does_not_retry(monkeypatch):
    error = errors.ClientError(429, {'error': {'code': 429, 'message': 'Quota exceeded'}})
    create = AsyncMock(side_effect=error)
    monkeypatch.setattr(llm, 'get_client', lambda: SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=create))))
    with pytest.raises(llm.LLMRequestError, match='quota exceeded'):
        await llm.generate_json_async('Return JSON.', 'Question')
    create.assert_awaited_once()


def test_gemini_key_is_required_even_if_old_groq_key_exists(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    monkeypatch.setenv('GROQ_API_KEY', 'old-key-not-used')
    with pytest.raises(EnvironmentError, match='GEMINI_API_KEY'):
        llm.api_key()


def test_model_factory_can_bind_all_tools_without_network(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key-no-network')
    model = llm.chat_model()
    assert model.model == llm.settings.model
    assert model.max_retries == 0
    assert model.bind_tools(build_tools(Runtime('schema-test'))) is not None


async def test_multiple_model_tool_calls_are_serial_and_deferred_after_question(client, monkeypatch):
    model = use_model(monkeypatch, [
        AIMessage(content='', tool_calls=[
            {'name': 'ask_user', 'args': {'question': 'Which recipient?'}, 'id': '1'},
            {'name': 'draft_email', 'args': {'recipient': 'a@example.com', 'body_intent': 'Hello'}, 'id': '2'},
        ]),
        AIMessage(content=[{'type': 'text', 'text': 'Thanks for the answer.'}]),
    ])
    task_id = (await client.post('/command', json={'command': 'Help with an email'})).json()['task_id']
    await wait_job()
    assert manager.active.question == 'Which recipient?'
    from app.storage import database as db
    assert await db.list_task_drafts(task_id) == []
    await client.post(f'/tasks/{task_id}/reply', json={'message': 'Please stop after this answer.'})
    await wait_job()
    assert any('Deferred until the user answers' in str(message.content) for message in model.seen[-1])
    events = await db.list_events(task_id)
    assert any(event.content == 'Thanks for the answer.' for event in events)
