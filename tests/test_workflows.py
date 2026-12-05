import asyncio
from unittest.mock import AsyncMock, Mock

from langchain_core.messages import AIMessage

from app.agent import runner
from app.agent.graph import build_graph
from app.agent.runner import manager
from app.services import approvals
from app.services.calendar_assistant import EventPlan
from app.services.email_assistant import EmailDraftPlan, EmailSendResult
from app.services.calendar_assistant.models import EventResult
from app.storage import database as db
from app.storage.models import EmailDraft
from conftest import PROFILE


class ScriptedModel:
    """Exercises the real graph/tool/API path without model or Google credentials."""
    def __init__(self, messages):
        self.messages = iter(messages)
        self.seen = []

    def bind_tools(self, tools, **kwargs):
        self.tools = tools
        return self

    async def ainvoke(self, messages):
        self.seen.append(messages)
        return next(self.messages)


def call(name, args, id):
    return AIMessage(content='', tool_calls=[{'name': name, 'args': args, 'id': id}])


def use_model(monkeypatch, messages):
    model = ScriptedModel(messages)
    monkeypatch.setattr(runner, 'build_graph', lambda runtime, tools: build_graph(runtime, tools, model=model))
    return model


async def wait_job():
    await asyncio.wait_for(manager.job, timeout=5)


async def test_compound_command_waits_for_every_approval(client, monkeypatch):
    from app.agent import tools
    await client.post('/user/profile', json=PROFILE)
    monkeypatch.setattr(tools, 'compose_email', AsyncMock(return_value=EmailDraftPlan('mentor@example.com', 'Meeting', 'Please meet.')))
    monkeypatch.setattr(tools, 'parse_schedule_intent', AsyncMock(return_value=EventPlan(
        'Meeting', '2026-12-07T15:00:00+05:30', '2026-12-07T16:00:00+05:30', 'Asia/Kolkata')))
    send = Mock(return_value=EmailSendResult(True, 'message-1'))
    create = Mock(return_value=EventResult(True, 'event-1'))
    monkeypatch.setattr(approvals, 'send_email', send)
    monkeypatch.setattr(approvals, 'create_event', create)
    use_model(monkeypatch, [
        call('draft_email', {'recipient': 'mentor@example.com', 'body_intent': 'Ask to meet'}, '1'),
        call('draft_calendar_event', {'schedule_request': 'Meet Monday at 3pm'}, '2'),
        AIMessage(content='Both drafts are ready for review.'),
    ])
    response = await client.post('/command', json={'command': 'Email my mentor and schedule a meeting'})
    task_id = response.json()['task_id']
    await wait_job()
    task = (await client.get(f'/status/{task_id}')).json()
    assert task['status'] == 'awaiting_confirmation'
    drafts = [event['data'] for event in task['events'] if event['type'] == 'draft_ready']
    assert [draft['module'] for draft in drafts] == ['email', 'calendar']
    send.assert_not_called()
    create.assert_not_called()
    email_id, calendar_id = [draft['draft_id'] for draft in drafts]
    assert (await client.post(f'/email/drafts/{email_id}/send')).json()['status'] == 'sent'
    assert (await client.get(f'/status/{task_id}')).json()['status'] == 'awaiting_confirmation'
    assert (await client.post(f'/calendar/drafts/{calendar_id}/confirm')).json()['status'] == 'created'
    assert (await client.get(f'/status/{task_id}')).json()['status'] == 'completed'
    send.assert_called_once()
    create.assert_called_once()


async def test_concurrent_approvals_call_external_service_once(client, monkeypatch):
    import time
    task = await db.create_task('Send one email')
    await db.update_task_status(task.task_id, 'awaiting_confirmation')
    draft = await db.create_email_draft(task.task_id, 'a@example.com', 'Subject', 'Body')
    def send(plan):
        time.sleep(0.05)
        return EmailSendResult(True)
    send = Mock(side_effect=send)
    monkeypatch.setattr(approvals, 'send_email', send)
    await asyncio.gather(*[client.post(f'/email/drafts/{draft.draft_id}/send') for _ in range(5)])
    assert send.call_count == 1
    assert (await db.get_email_draft(draft.draft_id)).status == 'sent'
    assert not await db.claim_draft(EmailDraft, draft.draft_id, 'processing')


async def test_question_pauses_and_resumes_same_workflow(client, monkeypatch):
    model = use_model(monkeypatch, [call('ask_user', {'question': 'What email address?'}, '1'), AIMessage(content='Thanks, understood.')])
    task_id = (await client.post('/command', json={'command': 'Help me draft an email'})).json()['task_id']
    await wait_job()
    assert (await client.get(f'/status/{task_id}')).json()['status'] == 'awaiting_input'
    assert (await client.post('/command', json={'command': 'Another task'})).status_code == 409
    response = await client.post(f'/tasks/{task_id}/reply', json={'message': 'mentor@example.com'})
    assert response.status_code == 200
    await wait_job()
    assert (await client.get(f'/status/{task_id}')).json()['status'] == 'completed'
    assert any('mentor@example.com' in str(message.content) for message in model.seen[-1])


async def test_failure_is_recorded_and_releases_workflow(client, monkeypatch):
    use_model(monkeypatch, [call('navigate_page', {'url': 'file:///private/file'}, '1')])
    task_id = (await client.post('/command', json={'command': 'Open a file'})).json()['task_id']
    await wait_job()
    response = (await client.get(f'/status/{task_id}')).json()
    assert response['status'] == 'failed'
    assert 'http' in response['error']
    assert manager.active is None


async def test_profile_and_history_survive_new_db_session(client):
    assert (await client.get('/user/profile')).status_code == 404
    assert (await client.post('/user/profile', json=PROFILE)).status_code == 200
    await client.post('/user/learned-fields', json={'answers': {' Favourite Sport ': 'Football'}})
    task = await db.create_task('History example')
    await db.add_event(task.task_id, 'step', 'Saved event')
    profile = (await client.get('/user/profile')).json()
    assert profile['name'] == PROFILE['name']
    assert (await db.get_learned_fields())['favourite sport'] == 'Football'
    history = (await client.get('/tasks')).json()
    assert history[0]['events'][0]['content'] == 'Saved event'
    assert (await client.get('/tasks?limit=0')).status_code == 422
    assert (await client.post('/command', json={'command': '   '})).status_code == 400


async def test_restart_preserves_pending_approvals_and_fails_interrupted_work(client):
    running = await db.create_task('Interrupted')
    await db.update_task_status(running.task_id, 'running')
    waiting = await db.create_task('Ready for approval')
    await db.update_task_status(waiting.task_id, 'awaiting_confirmation')
    draft = await db.create_email_draft(waiting.task_id, 'a@example.com', 'Subject', 'Body')
    await db.recover_interrupted_tasks()
    assert (await db.get_task(running.task_id)).status == 'failed'
    assert (await db.get_task(waiting.task_id)).status == 'awaiting_confirmation'
    assert (await db.get_email_draft(draft.draft_id)).status == 'pending_confirmation'


async def test_ambiguous_external_failure_is_not_automatically_retried(client, monkeypatch):
    task = await db.create_task('Send')
    await db.update_task_status(task.task_id, 'awaiting_confirmation')
    draft = await db.create_email_draft(task.task_id, 'a@example.com', 'Subject', 'Body')
    send = Mock(side_effect=TimeoutError('Connection lost'))
    monkeypatch.setattr(approvals, 'send_email', send)
    response = await client.post(f'/email/drafts/{draft.draft_id}/send')
    assert response.json()['status'] == 'failed'
    await client.post(f'/email/drafts/{draft.draft_id}/send')
    send.assert_called_once()
    assert (await db.get_task(task.task_id)).status == 'failed'
