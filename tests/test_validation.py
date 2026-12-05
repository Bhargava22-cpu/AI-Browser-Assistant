import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.email_assistant.composer import compose_email
from app.services.calendar_assistant import nl_parser
from app.services.llm import parse_json_response


async def test_email_requires_full_address_before_any_model_call():
    with pytest.raises(ValueError, match='literal recipient'):
        await compose_email({'name': 'Test'}, 'my mentor', 'Ask to meet')


@pytest.mark.parametrize('start,end', [
    ('2026-12-07T15:00:00', '2026-12-07T16:00:00'),
    ('2026-12-07T16:00:00+05:30', '2026-12-07T15:00:00+05:30'),
])
async def test_invalid_event_times_are_not_drafted(monkeypatch, start, end):
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(
        {'title': 'Meeting', 'start': start, 'end': end, 'attendees': []})))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=response))))
    monkeypatch.setattr(nl_parser, '_client_instance', lambda: client)
    with pytest.raises(ValueError):
        await nl_parser.parse_schedule_intent('Meet Monday')


def test_model_json_requires_object():
    assert parse_json_response('```json\n{"answer": "ok"}\n```') == {'answer': 'ok'}
    with pytest.raises(ValueError, match='JSON object'):
        parse_json_response('[1,2,3]')
