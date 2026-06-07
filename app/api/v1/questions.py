"""
POST /api/v1/questions/from-plan
Body: { "plan": <full InterviewPlan JSON> }
Returns the flat questions array from the plan.

This is stateless — the client passes the plan they got from /blueprint/generate.
"""
from fastapi import APIRouter
from pydantic import BaseModel

from app.schemas.interview_plan import InterviewPlan, Question
from app.services.questions_service import get_questions_from_plan
from typing import List

router = APIRouter(prefix="/questions", tags=["Questions"])


class QuestionsRequest(BaseModel):
    plan: InterviewPlan


class QuestionsResponse(BaseModel):
    total: int
    questions: List[Question]


@router.post("/from-plan", response_model=QuestionsResponse)
def questions_from_plan(req: QuestionsRequest):
    questions = get_questions_from_plan(req.plan)
    return QuestionsResponse(total=len(questions), questions=questions)
