from typing import List, Optional
from pydantic import BaseModel, Field

from app.schemas.interview_plan import Question


class AnswerSubmission(BaseModel):
    """What the client sends when submitting a candidate's answer."""
    question: Question = Field(description="The full question object that was asked")
    candidate_answer: str = Field(description="The candidate's verbatim answer")
    followup_index: Optional[int] = Field(
        default=None,
        description="If this answer is for a follow-up, which one (0-indexed). None = main question."
    )


class ScoreResult(BaseModel):
    """What the API returns after scoring an answer."""
    score: float = Field(description="Score on 1.0–5.0 rubric scale")
    score_percentage: float = Field(description="Score as percentage (score / 5 * 100)")
    rationale: str = Field(description="Brief justification for the score")
    matched_points: List[str] = Field(description="Expected points the candidate covered")
    missed_points: List[str] = Field(description="Expected points the candidate missed")
    red_flags_triggered: List[str] = Field(description="Red flags found in the answer")
    needs_followup: bool = Field(description="True if score < threshold and follow-ups remain")
    next_followup: Optional[str] = Field(
        default=None,
        description="The next follow-up question to ask, or None if done"
    )
    next_followup_index: Optional[int] = Field(
        default=None,
        description="Index of next_followup in the question's followups list"
    )
