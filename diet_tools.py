"""Nutrition tools for paired household members. Photos are interpreted in chat."""
from json import JSONDecodeError
from typing import Literal, Annotated

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from memory_tools import READ, WRITE, UPDATE
from oauth_storage import API_BASE, household_headers

Eater = Literal["self", "partner"]
Slot = Literal["breakfast", "lunch", "dinner", "snack", "drink", "other"]
Unit = Literal["g", "ml", "serving", "piece"]
Ref = Annotated[str, Field(pattern="^[0-9a-f]{32}$")]


class DietInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Part(DietInput):
    name: str = Field(description="Ingredient or product, with state such as cooked or drained")
    amount: float = Field(gt=0, description="Quantity actually used in this portion or batch")
    unit: Unit
    basis: float = Field(gt=0, description="Quantity in the same unit that the nutrients describe, often 100")
    nutrients: list[float | None] = Field(min_length=4, max_length=4,
        description="Per basis, in order [kcal, protein g, carbohydrate g, fat g]. Energy required. Unknown macros are null.")
    reference: str = Field(description="Brief source, e.g. package label or generic estimate. No image URLs or chat transcript.")
    estimated: bool = Field(description="True if the portion or nutrient data is estimated")


class Food(DietInput):
    name: str
    source: Literal["ingredients", "photo", "label", "recipe", "estimate"]
    parts: list[Part] = Field(min_length=1, max_length=80)
    notes: str | None = Field(default=None, description="Brief assumptions such as cooking oil, yield or substitutions")
    recipe_id: int | None = None


class Batch(DietInput):
    food: Food
    yield_amount: float = Field(gt=0, description="Total prepared yield including leftovers, after cooking")
    unit: Unit


class Change(DietInput):
    op: Literal["add", "set", "remove", "swap", "append"]
    index: int | None = Field(default=None, ge=0, description="Zero-based index in the reviewed version. Omit for append.")
    amount: float | None = Field(default=None, description="For add (signed delta) or set (new total), in the original unit")
    part: Part | None = Field(default=None, description="Only for swap or append")


class Portion(DietInput):
    eater: Eater
    food: Food | None = Field(default=None, description="For an individual meal without a saved template or batch")
    quantity: float | None = Field(default=None, gt=0, description="Only for a batch, amount eaten in the batch yield unit")
    food_id: Ref | None = Field(default=None, description="For a common food. Read the eater's serving first.")
    version: int | None = None
    serving_version: int | None = None
    scale: float | None = Field(default=None, gt=0, description="Multiplier applied to a saved serving before its changes")
    changes: list[Change] | None = None
    notes: str | None = Field(default=None, description="Only for a common food, e.g. a one-off portion assumption")


def diet_api(path: str, *, data=None, **query) -> dict:
    headers = household_headers()
    try:
        if data is None:
            response = httpx.get(API_BASE + "/diet/" + path, headers=headers,
                params={k: v for k, v in query.items() if v is not None}, timeout=20, follow_redirects=False)
        else:
            response = httpx.post(API_BASE + "/diet/" + path, headers=headers, json=data,
                                  timeout=20, follow_redirects=False)
        if response.status_code in (401, 403):
            raise PermissionError("Check your own Training connector pairing and Diet sharing permissions.")
        if response.status_code == 404:
            raise RuntimeError("Record unavailable or proposal expired. Check the current diary.")
        if response.status_code in (409, 422):
            detail = response.json().get("error", "")
            # Only relay known, fixed validation instructions, never raw upstream bodies.
            if detail.startswith("Possible duplicate."):
                raise ValueError("Possible duplicate. Ask if it is a second serving or a correction.")
            if detail.startswith("That name or alias"):
                raise ValueError("Alias in use. Search common foods or choose a distinct name.")
            if response.status_code == 409:
                raise ValueError("Preview expired or version changed. Read the current record and review again.")
            raise ValueError("Check portions, units, basis, nutrient order, Melbourne date and fields for this action.")
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, UnicodeError, JSONDecodeError):
        if path == "commit":
            raise RuntimeError("Save unconfirmed. Look up this operation before retrying with its original ID.") from None
        raise RuntimeError("Diet is temporarily unavailable.") from None


def propose(action, **fields):
    return diet_api("preview", data={"action": action, "data": {k: v for k, v in fields.items() if v is not None}})


def dumps(items):
    return None if items is None else [v.model_dump(exclude_none=True) for v in items]


def register_diet_tools(server):
    @server.tool(annotations=READ)
    def get_diet_context() -> dict:
        """Start food logging here. Resolve the paired person, partner, Melbourne date and separate view/log grants.
        Self is the paired speaker. A Training guest cannot use Diet. Do not infer intake from purchases or plans."""
        return diet_api("bootstrap")

    @server.tool(annotations=READ)
    def get_diet_diary(eater: Eater = "self", end: str | None = None, days: Literal[1, 7, 28] = 1) -> dict:
        """Read authorised food entries on end (YYYY-MM-DD, Melbourne, default today) plus daily totals, targets
        and complete-day averages for the requested window. Nutrients are kcal, protein g, carbs g, fat g."""
        return diet_api("diary", eater=eater, end=end, days=days)

    @server.tool(annotations=READ)
    def get_diet_entry(entry_id: Ref) -> dict:
        """Read a meal, exact portions, assumptions, author and revision before correcting an owned entry."""
        return diet_api("entry", id=entry_id)

    @server.tool(annotations=READ)
    def search_common_foods(query: str = "", eater: Eater = "self", offset: int = 0) -> dict:
        """Look up saved meals, aliases, products, ingredients and the eater's personal serving before logging a usual.
        Try shorter terms or empty query if needed. Ask about ambiguity. shared_only means personal defaults are private.
        Use version and serving_version from this result. Changes index parts from zero in this exact version."""
        return diet_api("foods", eater=eater, q=query, offset=offset, limit=15)

    @server.tool(annotations=WRITE)
    def preview_diet_meal(date: str, meal: Slot, portions: list[Portion], time: str | None = None,
                          batch: Batch | None = None, another: StrictBool = False) -> dict:
        """Preview food to log. Use only on a request to log. Resolve people with get_diet_context. Date is local
        YYYY-MM-DD, time HH:MM if known. Use one portion per eater. For a shared batch provide batch once plus
        eater and quantity per portion. Otherwise give food with components, OR food_id, version, serving_version
        and optional changes. Ask how much extra for vague modifiers. Keep one-off changes out of defaults.
        For photos/labels interpret in chat, check oil, cooked weights and serving size. Convert kJ to kcal / 4.184.
        Unknown macros stay null. Mark estimates. Never send image data. Only use another for an explicit repeat.
        Show the proposed portions, estimates and macros, ask for confirmation and only then call confirm_diet_change."""
        group = batch.model_dump(exclude_none=True) if batch else None
        if group:
            group["yield"] = group.pop("yield_amount")
        return propose("log_meal", date=date, meal=meal, time=time, portions=dumps(portions), batch=group, another=another)

    @server.tool(annotations=WRITE)
    def preview_diet_correction(entry_id: Ref, revision: int, remove: StrictBool = False,
                                date: str | None = None, time: str | None = None, meal: Slot | None = None,
                                changes: list[Change] | None = None, scale: float | None = None,
                                food: Food | None = None, notes: str | None = None) -> dict:
        """Preview a correction or removal of the speaker's own entry. Read the entry first. Use changes or full
        replacement food. remove=true needs only the ID and revision. Show before and after and ask to confirm.
        A correction leaves the partner's portion and saved serving unchanged."""
        return propose("void_entry" if remove else "correct_entry", entry_id=entry_id, revision=revision,
                       date=date, time=time, meal=meal, changes=dumps(changes), scale=scale, notes=notes,
                       food=food.model_dump(exclude_none=True) if food else None)

    @server.tool(annotations=WRITE)
    def preview_common_food(action: Literal["save_food", "update_food", "save_serving", "archive_food"],
                            name: str | None = None, kind: Literal["meal", "product", "ingredient"] | None = None,
                            aliases: list[str] | None = None, parts: list[Part] | None = None,
                            notes: str | None = None, shared: StrictBool | None = None,
                            food_id: Ref | None = None, version: int | None = None, serving_version: int | None = None,
                            amounts: list[float] | None = None, adopt: StrictBool | None = None) -> dict:
        """Preview a reusable common food only when requested. No intake is logged. Search first.
        save_food requires name, kind and parts for ONE default serving. shared defaults false. Confirm sharing.
        update_food replaces the owner's full base definition, including aliases and notes. Supply food_id and version.
        save_serving changes only your future default. Use food_id, version, serving_version, optional aliases and
        amounts in the current part order. adopt true uses the latest base. archive_food needs only food_id and version.
        Show exact changes, scope and values, then ask for confirmation."""
        return propose(action, name=name, kind=kind, aliases=aliases, parts=dumps(parts), notes=notes, shared=shared,
                       food_id=food_id, version=version, serving_version=serving_version, amounts=amounts, adopt=adopt)

    @server.tool(annotations=UPDATE)
    def confirm_diet_change(operation_id: Ref, confirmed: StrictBool) -> dict:
        """Commit the reviewed Diet preview within 15 minutes only after the user confirms its exact contents.
        Reuse the same ID on retries. Report success only after receipt. No confirmation for unrelated changes."""
        if confirmed is not True:
            raise ValueError("Review and confirm the exact proposed change first.")
        return diet_api("commit", data={"operation_id": operation_id, "confirmed": True})

    @server.tool(annotations=READ)
    def get_diet_operation(operation_id: Ref) -> dict:
        """Look up your own Diet receipt after an uncertain save. Retry only the same confirmed operation if pending."""
        return diet_api("operation", id=operation_id)
