"""Private training tools. The upstream Auth0 subject is never a tool input."""
from uuid import UUID

import httpx
from memory_tools import READ, UPDATE
from oauth_storage import API_BASE, household_headers


def training_read(path: str, **filters) -> dict:
    headers = {**household_headers(), "X-CH-Training": "1"}
    try:
        response = httpx.get(
            API_BASE + "/training/" + path,
            headers=headers,
            params={k: v for k, v in filters.items() if v != ""},
            follow_redirects=False, timeout=20,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise RuntimeError("Training records are unavailable for this account.") from None


def training_write(path: str, confirmed: bool, **fields) -> dict:
    """POST to a fixed operation using only identity from the verified token."""
    if confirmed is not True:
        raise ValueError("Review the exact changes and ask for confirmation first.")
    headers = {**household_headers(), "X-CH-Training": "1"}
    try:
        response = httpx.post(
            API_BASE + "/training/" + path,
            headers=headers, json={**fields, "confirmed": True},
            follow_redirects=False, timeout=20,
        )
        if response.status_code in (400, 404, 409):
            raise RuntimeError("Change rejected. Refresh current records, check versions and values, then review again.")
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise RuntimeError("Could not confirm save. Check the current record before retrying.") from None


def register_training_tools(server):
    @server.tool(annotations=READ)
    def get_couplehub_connector_id() -> dict:
        """Show your pairing ID. Enter it only in your own CoupleHub Training account."""
        return {"connector_id": household_headers()["X-CH-Training-Subject"]}

    @server.tool(annotations=READ)
    def get_training_programmes() -> dict:
        """List assigned training plans, exercise IDs and your personal targets."""
        return training_read("plans")

    @server.tool(annotations=READ)
    def get_workout_sessions(from_date: str = "", to_date: str = "", family: str = "",
                             plan_id: str = "", status: str = "", limit: int = 20, offset: int = 0) -> dict:
        """Your own workouts, newest first. Inclusive local dates YYYY-MM-DD. Pass next as offset."""
        return training_read("sessions", **{"from": from_date, "to": to_date},
                             family=family, plan_id=plan_id, status=status, limit=min(100, max(1, limit)),
                             offset=max(0, offset))

    @server.tool(annotations=READ)
    def get_workout_session(session_id: UUID) -> dict:
        """Read one of your own sessions, including manual sets, timing and feedback."""
        return training_read(f"sessions/{session_id}")

    @server.tool(annotations=READ)
    def get_training_progress(exercise_id: UUID, from_date: str = "", to_date: str = "",
                              family: str = "", limit: int = 30, offset: int = 0) -> dict:
        """Your chronological results for an exercise, with targets, actuals, and feedback."""
        return training_read("progress", exercise_id=str(exercise_id), family=family,
                             **{"from": from_date, "to": to_date}, limit=min(100, max(1, limit)),
                             offset=max(0, offset))

    @server.tool(annotations=READ)
    def get_progression_groups() -> dict:
        """Your linked exercises, individual member keys, equipment steps, streaks and current version. Group IDs are local to you."""
        return training_read("groups")

    @server.tool(annotations=READ)
    def get_progression_history(before: int | None = None, limit: int = 20) -> dict:
        """Your latest progression decisions, corrections, deletions and rule changes. Page with returned before."""
        return training_read("decisions", before=before or "", limit=min(100, max(1, limit)))

    @server.tool(annotations=UPDATE)
    def update_workout_session(session_id: UUID, revision: int, changes: dict, confirmed: bool) -> dict:
        """Correct your saved session only after explicit confirmation. Read it first. changes may include note, effort and items keyed by workout item id. Item fields: note, difficulty (Too easy, Just fine, Too hard), choice (auto, advance, keep), results (complete ordered list of target, load and optional rounds, preserves existing times by position). Review recalculation with the user."""
        return training_write("edit-session", confirmed, id=str(session_id), revision=revision, changes=changes)

    @server.tool(annotations=UPDATE)
    def delete_workout_session(session_id: UUID, revision: int, confirmed: bool) -> dict:
        """Remove only one saved session from your history and recalculate progression. Read it first and get explicit confirmation of its date and plan. Never delete a programme."""
        return training_write("delete-session", confirmed, id=str(session_id), revision=revision)

    @server.tool(annotations=UPDATE)
    def update_training_programme(plan_id: UUID, version: int, personal_version: int, progress_version: int,
                                  confirmed: bool, values: dict | None = None,
                                  items: list[dict] | None = None) -> dict:
        """Update only your version after confirmation. Read get_training_programmes first. Send values keyed by slot with changed prescription fields (sets, target, load, rest, first, between, rounds, pairRest), OR a full ordered private items list for structural changes. Show affected linked targets before committing. Never change the shared template."""
        if (items is None) == (values is None):
            raise ValueError("Choose either values or items.")
        return training_write("programme", confirmed, id=str(plan_id), version=version,
                              personalVersion=personal_version, progressVersion=progress_version,
                              **({"items": items} if items is not None else {"values": values}))

    @server.tool(annotations=UPDATE)
    def link_exercise_progression(group: str, other: str, version: int, confirmed: bool,
                                  changes: dict | None = None) -> dict:
        """Link both complete groups for this account. Show all affected plans and get confirmation. First group's targets and rules win unless changes supplied. Starts a fresh streak. Use get_progression_groups first."""
        return training_write("groups", confirmed, action="link", group=group, other=other,
                              version=version, changes=changes or {})

    @server.tool(annotations=UPDATE)
    def unlink_exercise_progression(group: str, key: str, version: int, confirmed: bool,
                                    changes: dict | None = None) -> dict:
        """Split one member key from get_progression_groups into its own group. Keep targets unless changes supplied. Get explicit confirmation first."""
        return training_write("groups", confirmed, action="unlink", group=group, key=key,
                              version=version, changes=changes or {})

    @server.tool(annotations=UPDATE)
    def update_progression_rules(group: str, version: int, changes: dict, confirmed: bool) -> dict:
        """Set personal progression rules for all linked entries after showing affected plans and getting confirmation. Changes may include ladder (increasing reps), step (kg), levels (loads ordered easiest to hardest), assisted (reverse kg), seconds (timer step), manual, load and target. Resets streaks. Fingers stay manual."""
        return training_write("groups", confirmed, action="rules", group=group, version=version, changes=changes)
