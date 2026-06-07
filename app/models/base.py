from abc import ABC, abstractmethod
from typing import Optional
from app.schemas.interview_plan import InterviewPlan
from app.schemas.blueprint_request import BlueprintRequest


class BaseBlueprintModel(ABC):

    @abstractmethod
    def generate_plan(
        self,
        request: BlueprintRequest,
        resume_text: str,
        pack: Optional[dict] = None,
    ) -> InterviewPlan:
        ...
