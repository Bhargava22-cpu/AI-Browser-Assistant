import asyncio

from fastapi.testclient import TestClient

from app.main import app
from app.storage import database as db


def test_subscribers_receive_same_history_and_cursor_replays_only_new_events(isolated_db):
    with TestClient(app) as client:
        async def seed():
            task = await db.create_task('Replay log')
            first = await db.add_event(task.task_id, 'step', 'First')
            second = await db.add_event(task.task_id, 'draft_ready', 'Ready', module='email', draft_id='example')
            await db.update_task_status(task.task_id, 'awaiting_confirmation')
            return task.task_id, first.id, second.id
        task_id, first_id, second_id = client.portal.call(seed)
        def read(after=0):
            messages = []
            with client.websocket_connect(f'/ws/{task_id}?after={after}') as ws:
                while True:
                    message = ws.receive_json()
                    messages.append(message)
                    if message['type'] == 'done':
                        break
            return messages
        first, second = read(), read()
        assert first == second
        assert [event['content'] for event in first if event.get('id')] == ['First', 'Ready']
        resumed = read(first_id)
        assert [event['id'] for event in resumed if event.get('id')] == [second_id]
        with client.websocket_connect('/ws/missing') as ws:
            assert ws.receive_json()['type'] == 'error'


def test_two_live_subscribers_each_receive_new_events(isolated_db):
    with TestClient(app) as client:
        async def seed():
            task = await db.create_task('Live events')
            await db.update_task_status(task.task_id, 'running')
            return task.task_id
        task_id = client.portal.call(seed)
        with client.websocket_connect(f'/ws/{task_id}') as first:
            with client.websocket_connect(f'/ws/{task_id}') as second:
                assert first.receive_json()['status'] == 'running'
                assert second.receive_json()['status'] == 'running'
                async def finish():
                    await db.add_event(task_id, 'step', 'New live event')
                    await db.update_task_status(task_id, 'completed')
                client.portal.call(finish)
                for ws in (first, second):
                    messages = []
                    while True:
                        message = ws.receive_json()
                        messages.append(message)
                        if message['type'] == 'done':
                            break
                    assert [m['content'] for m in messages if m.get('id')] == ['New live event']
