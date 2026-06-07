from typing import Optional
from langchain_anthropic import ChatAnthropic

from app.core.config import settings
from app.models.base import BaseBlueprintModel
from app.models.prompts import BLUEPRINT_PROMPT, build_prompt_vars
from app.schemas.blueprint_request import BlueprintRequest
from app.schemas.interview_plan import InterviewPlan


class ClaudeBlueprintModel(BaseBlueprintModel):

    def __init__(self):
        base_llm = ChatAnthropic(
            model=settings.CLAUDE_MODEL,
            api_key=settings.ANTHROPIC_API_KEY,
            temperature=0,
            max_tokens=8192,  # increased — questions array adds length
        )
        structured_llm = base_llm.with_structured_output(
            InterviewPlan,
            method="json_schema",
        )
        self.chain = BLUEPRINT_PROMPT | structured_llm

    def generate_plan(
        self,
        request: BlueprintRequest,
        resume_text: str,
        pack: Optional[dict] = None,
    ) -> InterviewPlan:
        prompt_vars = build_prompt_vars(request, resume_text, pack)
        return self.chain.invoke(prompt_vars)
