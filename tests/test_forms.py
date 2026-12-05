from types import SimpleNamespace
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage

from app.agent import tools
from app.agent.runner import manager
from app.services.form_filling import FormFillResult
from app.services.form_filling.models import FieldSpec, FieldType, FillOutcome, PreviewResult
from app.storage import database as db
from conftest import PROFILE
from test_workflows import use_model, call, wait_job


async def test_form_missing_fields_pause_and_resume_remaining_actions(client, monkeypatch):
    from app.agent import runner
    await client.post('/user/profile', json=PROFILE)
    field = FieldSpec('sport', None, '#sport', 'Favourite sport', FieldType.TEXT)
    result = FormFillResult('id', 'https://example.com/form', [], [field], None, PreviewResult(None, []))
    monkeypatch.setattr(tools, 'get_worker', lambda: object())
    monkeypatch.setattr(tools, 'fill_form', lambda *args: result)
    monkeypatch.setattr(runner, 'get_worker', lambda: object())
    monkeypatch.setattr(runner, 'answer_missing_fields', lambda *args: ([FillOutcome(field, True)], [], {'favourite sport': 'Football'}))
    model = use_model(monkeypatch, [
        call('fill_profile_form', {'target_url': 'https://example.com/form'}, '1'),
        AIMessage(content='Your form is filled and ready for manual review.'),
    ])
    task_id = (await client.post('/command', json={'command': 'Fill my form'})).json()['task_id']
    await wait_job()
    assert len(model.seen) == 1  # graph stops before making up a missing answer
    assert (await db.get_task(task_id)).status == 'awaiting_input'
    await client.post(f'/tasks/{task_id}/reply', json={'message': 'Football'})
    await wait_job()
    assert (await db.get_learned_fields())['favourite sport'] == 'Football'
    assert (await db.get_task(task_id)).status == 'completed'
    assert not any('submit' in tool.name or 'send' in tool.name for tool in model.tools)


def test_failed_followup_fill_is_not_remembered(monkeypatch):
    from app.services import form_filling
    field = FieldSpec('sport', None, '#sport', 'Favourite sport', FieldType.TEXT)
    monkeypatch.setattr(form_filling, 'match_reply_to_fields', lambda *args: {'sport': 'Football'})
    monkeypatch.setattr(form_filling, 'apply_field_plan', lambda plans: ([FillOutcome(field, False, 'Detached frame')], []))
    worker = SimpleNamespace(run=lambda fn: fn(None))
    outcomes, missing, learned = form_filling.answer_missing_fields(worker, [field], 'Football')
    assert learned == {}
    assert missing == [field]
    assert not outcomes[0].success


async def test_paused_workflow_can_be_cancelled(client, monkeypatch):
    use_model(monkeypatch, [call('ask_user', {'question': 'Which page?'}, '1')])
    task_id = (await client.post('/command', json={'command': 'Read a page'})).json()['task_id']
    await wait_job()
    assert (await client.post(f'/tasks/{task_id}/cancel')).json()['status'] == 'cancelled'
    assert manager.active is None
