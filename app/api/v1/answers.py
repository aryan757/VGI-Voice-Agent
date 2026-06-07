"""
POST /api/v1/answers/score
Body: { "question": <Question JSON>, "candidate_answer": "<text>", "followup_index": null }

Returns: ScoreResult with score, rationale, and next_followup (if needed).
"""
from fastapi import APIRouter, HTTPException

from app.schemas.answer import AnswerSubmission, ScoreResult
from app.services.answers_service import evaluate_answer

router = APIRouter(prefix="/answers", tags=["Answers"])


@router.post("/score", response_model=ScoreResult)
def score_endpoint(submission: AnswerSubmission):
    try:
        return evaluate_answer(submission)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Scoring failed: {str(exc)}",
        )
