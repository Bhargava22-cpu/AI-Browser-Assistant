"""Reuse field mapping/generation while the extension owns DOM access and filling."""
import asyncio

from pydantic import BaseModel, Field

from app.services import browser_bridge
from app.services.form_filling.mapper import map_fields_to_profile, normalize_label
from app.services.form_filling.generator import generate_long_text_batch
from app.services.form_filling.models import FieldSpec, FieldType, FieldSource
from app.services.form_filling.profile_utils import flatten_profile
from app.services.form_filling.reply_matcher import match_reply_to_fields


class RemoteField(BaseModel):
    id: str = Field(max_length=100)
    label: str = Field(max_length=500)
    type: FieldType
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=200)


class FormSnapshot(BaseModel):
    url: str = Field(max_length=4000)
    revision: str = Field(max_length=100)
    fields: list[RemoteField] = Field(max_length=200)
    warnings: list[str] = Field(default_factory=list, max_length=20)


def field_specs(snapshot):
    return [FieldSpec(f.id, None, f.id, f.label, f.type, f.required, f.options) for f in snapshot.fields]


async def apply(runtime, answers):
    context = runtime.remote_form
    result = await browser_bridge.request(runtime.task_id, runtime.client_id, "fill_fields", {
        "url": context["url"], "revision": context["revision"], "answers": answers,
    })
    outcomes = result.get("fields", [])
    if not isinstance(outcomes, list) or {o.get("id") for o in outcomes} != {a["id"] for a in answers}:
        raise ValueError("Extension returned incomplete field results")
    await runtime.emit("form_result", "Review the filled form in your tab. Submit it manually.", fields=outcomes)
    if any(o.get("success") is not True for o in outcomes):
        raise ValueError("Some fields could not be filled; review the form before retrying")
    return outcomes


async def fill(runtime, profile, target_url=""):
    if target_url:
        await browser_bridge.request(runtime.task_id, runtime.client_id, "navigate_page", {"url": target_url})
    snapshot = FormSnapshot.model_validate(await browser_bridge.request(runtime.task_id, runtime.client_id, "inspect_form"))
    runtime.remote_form = {"url": snapshot.url, "revision": snapshot.revision}
    specs = field_specs(snapshot)
    if not specs:
        raise ValueError("No editable form fields found in the selected page")
    flat = flatten_profile(profile)
    plans, warnings = await asyncio.to_thread(map_fields_to_profile, specs, flat, profile.get("learned_fields"))
    generated, extra = await asyncio.to_thread(generate_long_text_batch,
        [p.field for p in plans if p.source == FieldSource.GENERATED], flat)
    answers, missing = [], []
    for plan in plans:
        value = generated.get(plan.field.marker_id) if plan.source == FieldSource.GENERATED else plan.value
        if plan.source == FieldSource.MISSING or value is None or value == "":
            missing.append(plan.field)
        else:
            answers.append({"id": plan.field.marker_id, "value": value})
    if answers:
        await apply(runtime, answers)
    for warning in [*snapshot.warnings, *warnings, *extra]:
        await runtime.emit("step", warning, source="form")
    runtime.missing_fields = missing
    if missing:
        runtime.question = "Please provide: " + ", ".join(f.label for f in missing)
        await runtime.emit("input_required", runtime.question)
    return {"filled": len(answers), "missing": [f.label for f in missing], "submitted": False}


async def answer(runtime, message):
    answers = await asyncio.to_thread(match_reply_to_fields, message, runtime.missing_fields)
    matched = [f for f in runtime.missing_fields if f.marker_id in answers]
    if matched:
        await apply(runtime, [{"id": f.marker_id, "value": answers[f.marker_id]} for f in matched])
        await runtime.save_answers({normalize_label(f.label): answers[f.marker_id] for f in matched if f.label})
    runtime.missing_fields = [f for f in runtime.missing_fields if f not in matched]
