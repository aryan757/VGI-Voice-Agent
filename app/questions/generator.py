"""
Optional helper if you need to (re)generate questions from an existing plan
without re-calling the blueprint LLM. Not used in the main flow today, but
useful for testing and future caching.
"""
from typing import List
from app.schemas.interview_plan import InterviewPlan, Question


def flatten_questions(plan: InterviewPlan) -> List[Question]:
    """Return the plan's questions list as-is. Hook for future filtering/sorting."""
    return plan.questions
