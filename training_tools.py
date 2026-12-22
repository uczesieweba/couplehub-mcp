"""Read-only training tools. The upstream Auth0 subject is never a tool input."""
from uuid import UUID

import httpx
from memory_tools import READ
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
