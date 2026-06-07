"""
Service for the questions endpoint: takes a full InterviewPlan
and returns the flat questions list (with metadata).
"""
from typing import List
from app.schemas.interview_plan import InterviewPlan, Question


def get_questions_from_plan(plan: InterviewPlan) -> List[Question]:
    """Return the questions array from a plan. Simple passthrough today."""
    return plan.questions


def get_question_by_id(plan: InterviewPlan, question_id: str) -> Question | None:
    """Find a specific question in the plan by its ID."""
    for q in plan.questions:
        if q.id == question_id:
            return q
    return None
