"""Owns the single active workflow; resumes questions on the same graph and page."""
import asyncio
import json
from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage

from app.agent.graph import build_graph
from app.agent.tools import build_tools
from app.config import settings
from app.services.form_filling import answer_missing_fields, describe_missing_field
from app.services.browser import get_worker
from app.services import extension_forms
from app.storage import database as db


class WorkflowBusy(ValueError):
    pass


async def set_status(task_id, status, error=None):
    await db.update_task_status(task_id, status, error)
    await db.add_event(task_id, "status_changed", status, status=status, error=error)


async def settle_task(task_id):
    async with _settle_lock:
        await _settle_task(task_id)


_settle_lock = asyncio.Lock()


async def _settle_task(task_id):
    task = await db.get_task(task_id)
    if task is None or task.status in {"failed", "cancelled", "running", "pending", "awaiting_input"}:
        return
    drafts = await db.list_task_drafts(task_id)
    if any(d.status == "failed" for d in drafts):
        await set_status(task_id, "failed", "An approved action failed. Review its draft for details.")
    elif any(d.status in {"pending_confirmation", "processing", "revising"} for d in drafts):
        await set_status(task_id, "awaiting_confirmation")
    else:
        await set_status(task_id, "completed")


@dataclass
class Runtime:
    task_id: str
    messages: list = field(default_factory=list)
    missing_fields: list = field(default_factory=list)
    question: str = ""
    graph: object = None
    client_id: str | None = None
    remote_form: dict = field(default_factory=dict)

    async def emit(self, kind, content="", **data):
        return await db.add_event(self.task_id, kind, content, **data)

    async def profile(self):
        row = await db.get_user_profile()
        if row is None:
            raise ValueError("Save your profile in the Profile tab before using this tool")
        data = row.model_dump()
        for name in ("address", "skills", "learned_fields"):
            data[name] = json.loads(data[name])
        data.pop("id", None)
        return data

    async def save_answers(self, answers):
        await db.save_learned_fields(answers)


class WorkflowManager:
    def __init__(self):
        self.active = None
        self.job = None
        self._lock = asyncio.Lock()

    async def submit(self, command, client_id=None):
        async with self._lock:
            if self.active is not None:
                raise WorkflowBusy("Finish the active workflow or answer its question before starting another command")
            if not command.strip():
                raise ValueError("Enter a command")
            task = await db.create_task(command.strip(), client_id)
            runtime = Runtime(task.task_id, messages=[HumanMessage(content=command.strip())], client_id=client_id)
            self.active = runtime
            self.job = asyncio.create_task(self._run(runtime))
            return task

    async def _run(self, runtime):
        paused = False
        try:
            await set_status(runtime.task_id, "running")
            if runtime.graph is None:
                runtime.graph = build_graph(runtime, build_tools(runtime))
            result = await runtime.graph.ainvoke({"messages": runtime.messages},
                                                config={"recursion_limit": settings.max_graph_steps})
            runtime.messages = result["messages"]
            if runtime.question:
                paused = True
                await set_status(runtime.task_id, "awaiting_input")
                return
            await set_status(runtime.task_id, "awaiting_confirmation")
            await settle_task(runtime.task_id)
        except asyncio.CancelledError:
            paused = False
            await set_status(runtime.task_id, "failed", "Execution stopped during server shutdown")
            raise
        except Exception as exc:
            paused = False
            runtime.question = ""
            await runtime.emit("error", str(exc))
            await set_status(runtime.task_id, "failed", str(exc))
        finally:
            # A fast reply can already have started the next run. The paused run
            # must not release that same runtime by inspecting its newer DB status.
            if not paused and self.active is runtime:
                self.active = None

    async def reply(self, task_id, message):
        async with self._lock:
            runtime = self.active
            task = await db.get_task(task_id)
            if runtime is None or runtime.task_id != task_id or task.status != "awaiting_input":
                raise ValueError("This task has no active question; start a new command if the server restarted")
            if not message.strip():
                raise ValueError("Enter an answer")
            await set_status(task_id, "pending")
            self.job = asyncio.create_task(self._resume(runtime, message))

    async def _resume(self, runtime, message):
        task_id = runtime.task_id
        try:
            await set_status(task_id, "running")
            await runtime.emit("step", message, source="user")
            if runtime.missing_fields:
                if runtime.client_id:
                    await extension_forms.answer(runtime, message)
                else:
                    outcomes, missing, learned = await asyncio.to_thread(
                        answer_missing_fields, get_worker(), runtime.missing_fields, message)
                    if learned:
                        await db.save_learned_fields(learned)
                    runtime.missing_fields = missing
                    await runtime.emit("form_result", "Updated form fields",
                        fields=[{"label": o.field.label, "success": o.success, "error": o.error} for o in outcomes])
                if runtime.missing_fields:
                    runtime.question = "Still need: " + ", ".join(describe_missing_field(f) for f in runtime.missing_fields)
                    await runtime.emit("input_required", runtime.question)
                    await set_status(task_id, "awaiting_input")
                    return
            runtime.question = ""
            runtime.messages.append(HumanMessage(content=f"Answer to your question: {message}. Continue the original request. Any form is still unsubmitted."))
            await self._run(runtime)
        except asyncio.CancelledError:
            await set_status(task_id, "failed", "Execution stopped during server shutdown")
            self.active = None
            raise
        except Exception as exc:
            runtime.question = ""
            await runtime.emit("error", str(exc))
            await set_status(task_id, "failed", str(exc))
            self.active = None

    async def cancel(self, task_id):
        async with self._lock:
            runtime = self.active
            if runtime is None or runtime.task_id != task_id:
                raise ValueError("Only an active workflow can be cancelled; resolve pending drafts separately")
            # A worker-thread browser operation cannot be safely interrupted midway.
            if self.job and not self.job.done():
                raise WorkflowBusy("Wait for the current action to finish before cancelling")
            await set_status(task_id, "cancelled")
            self.active = None

    async def shutdown(self):
        if self.job and not self.job.done():
            self.job.cancel()
            await asyncio.gather(self.job, return_exceptions=True)
        self.active = None


manager = WorkflowManager()
