import json
import re
from typing import Optional

from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint
from langchain_core.messages import SystemMessage, HumanMessage

from app.core.config import settings
from app.models.base import BaseBlueprintModel
from app.models.prompts import SYSTEM_PROMPT, HUMAN_PROMPT_TEMPLATE, build_prompt_vars
from app.schemas.blueprint_request import BlueprintRequest
from app.schemas.interview_plan import InterviewPlan

JSON_SUFFIX = """

IMPORTANT: Return ONLY a raw JSON object. No markdown fences. Start with { and end with }.
"""


class HuggingFaceBlueprintModel(BaseBlueprintModel):

    def __init__(self):
        endpoint = HuggingFaceEndpoint(
            repo_id=settings.HUGGINGFACE_MODEL,
            huggingfacehub_api_token=settings.HUGGINGFACE_API_TOKEN,
            max_new_tokens=8192,
            temperature=0.1,
            task="text-generation",
        )
        self.llm = ChatHuggingFace(llm=endpoint)

    def generate_plan(
        self,
        request: BlueprintRequest,
        resume_text: str,
        pack: Optional[dict] = None,
    ) -> InterviewPlan:
        prompt_vars = build_prompt_vars(request, resume_text, pack)
        human_content = HUMAN_PROMPT_TEMPLATE.format(**prompt_vars) + JSON_SUFFIX
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=human_content),
        ]
        response = self.llm.invoke(messages)
        json_str = _extract_json(response.content)
        data = json.loads(json_str)
        return InterviewPlan.model_validate(data)


def _extract_json(text: str) -> str:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    start = text.find("{")
    if start == -1:
        raise ValueError(f"No JSON found in model response:\n{text[:300]}")
    depth = 0
    for i, ch in enumerate(text[start:], start=start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    raise ValueError("Unclosed JSON in model response.")
