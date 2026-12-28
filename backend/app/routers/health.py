import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request

from app import db

logger = logging.getLogger(__name__)

router = APIRouter()

DATABASE_CHECK_SECONDS = 3


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    """Reports whether the LLM config was found at boot. A deployment can look
    healthy while every deliberation quietly returns stub reports, so this
    surfaces the one thing that failure mode otherwise hides."""
    return {
        "status": "ok",
        "settings_path": getattr(request.app.state, "settings_path", None),
        "settings_found": getattr(request.app.state, "settings_found", None),
    }


def _ping_database() -> None:
    with db.get_pool().connection(timeout=DATABASE_CHECK_SECONDS) as conn:
        conn.execute("SELECT 1")


# HEAD because some uptime monitors send it by default.
@router.api_route("/health/db", methods=["GET", "HEAD"])
async def database_health() -> dict[str, str]:
    """For an uptime monitor. Docker uses /health, because a restart of the API does
    not repair the database."""
    try:
        # The pool timeout does not limit a query on a connection that went silent.
        await asyncio.wait_for(asyncio.to_thread(_ping_database), DATABASE_CHECK_SECONDS)
    except Exception as exc:
        logger.warning("Database check failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The database is not available.") from exc
    return {"status": "ok"}
