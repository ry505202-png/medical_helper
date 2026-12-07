"""AI Decision Intelligence API endpoints (Core Feature 5)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, require_authenticated_user
from app.core.auth import AuthenticatedActor
from app.core.config import Settings
from app.schemas.explain import (
    AssistantQueryRequest,
    AssistantResponse,
    RiskExplanationResponse,
)
from app.services.explain import (
    InvalidRiskIdError,
    RiskNotFoundError,
    answer_assistant_question,
    explain_risk,
)

router = APIRouter(tags=["ai-decision-intelligence"])


@router.get(
    "/explanations/{risk_id}",
    response_model=RiskExplanationResponse,
    summary="Explain a stockout/expiry risk using grounded model data",
)
def get_risk_explanation(
    risk_id: Annotated[
        str,
        Path(
            min_length=3,
            max_length=80,
            description="Composite risk identifier (e.g., FAC-A:MED-X).",
        ),
    ],
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    as_of_date: Annotated[
        date | None,
        Query(description="Reference anchor date (YYYY-MM-DD); defaults to today."),
    ] = None,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> RiskExplanationResponse:
    """Return a grounded AI explanation (or offline template fallback) for a risk."""
    _ = actor
    try:
        return explain_risk(db, risk_id=risk_id, as_of_date=as_of_date, settings=settings)
    except InvalidRiskIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except RiskNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/assistant",
    response_model=AssistantResponse,
    summary="Ask natural-language supply-chain questions grounded in MediSync data",
)
def post_assistant_question(
    payload: AssistantQueryRequest,
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> AssistantResponse:
    """Answer natural-language questions strictly from simulated data with injection guardrails."""
    _ = actor
    return answer_assistant_question(
        db,
        question=payload.question,
        as_of_date=payload.as_of_date,
        settings=settings,
    )
