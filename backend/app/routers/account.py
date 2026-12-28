from fastapi import APIRouter, Depends, HTTPException, Response

from app import auth
from app.repositories import accounts
from app.services import orchestration

router = APIRouter()


@router.delete("/account", status_code=204, dependencies=[Depends(auth.verify_origin)])
def delete_account(response: Response, user_id: str = Depends(auth.get_current_user)) -> None:
    """Permanently delete the caller's sign-in account and everything they stored."""
    try:
        run_ids = accounts.delete_account(user_id)
    except accounts.AccountsUnavailable as exc:
        raise HTTPException(
            status_code=503, detail="This server cannot delete accounts."
        ) from exc
    # After the commit. A worker that is mid-call finishes that one call, and its
    # writes find no decision to land on.
    for run_id in run_ids:
        orchestration.request_cancel(run_id)
    auth.clear_session_cookie(response)
