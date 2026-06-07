"""
LLM-as-judge: scores a candidate's answer against expected points.
Uses the same provider as the blueprint generator (ACTIVE_MODEL).
"""
from typing import List
from pydantic import BaseModel, Field

from app.core.config import settings
from app.rubrics.prompts import JUDGE_PROMPT


class JudgeOutput(BaseModel):
    """The structured output we force the judge LLM to return."""
    score: float = Field(description="Score on 1.0–5.0 rubric")
    rationale: str = Field(description="1-2 sentence justification")
    matched_points: List[str] = Field(description="Expected points covered by the answer")
    missed_points: List[str] = Field(description="Expected points not covered")
    red_flags_triggered: List[str] = Field(description="Red flags found in the answer")


def _get_judge_llm():
    """
    Build a judge LLM using the same provider as the blueprint generator.
    Returns a chain that produces a JudgeOutput.
    """
    provider = settings.ACTIVE_MODEL.lower()

    if provider == "claude":
        from langchain_anthropic import ChatAnthropic
        llm = ChatAnthropic(
            model=settings.CLAUDE_MODEL,
            api_key=settings.ANTHROPIC_API_KEY,
            temperature=0,
            max_tokens=1024,
        )
        return JUDGE_PROMPT | llm.with_structured_output(
            JudgeOutput, method="json_schema"
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            temperature=0,
            max_tokens=1024,
        )
        return JUDGE_PROMPT | llm.with_structured_output(
            JudgeOutput, method="json_schema"
        )

    if provider == "huggingface":
        # HF doesn't support structured output natively; fall back to manual parsing
        import json
        import re
        from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint
        from langchain_core.messages import SystemMessage, HumanMessage
        from app.rubrics.prompts import JUDGE_SYSTEM_PROMPT, JUDGE_HUMAN_TEMPLATE

        endpoint = HuggingFaceEndpoint(
            repo_id=settings.HUGGINGFACE_MODEL,
            huggingfacehub_api_token=settings.HUGGINGFACE_API_TOKEN,
            max_new_tokens=1024,
            temperature=0.1,
            task="text-generation",
        )
        llm = ChatHuggingFace(llm=endpoint)

        class HFJudgeWrapper:
            def invoke(self, vars):
                msgs = [
                    SystemMessage(content=JUDGE_SYSTEM_PROMPT),
                    HumanMessage(content=JUDGE_HUMAN_TEMPLATE.format(**vars) +
                                "\n\nReturn ONLY a JSON object. Start with { end with }."),
                ]
                resp = llm.invoke(msgs)
                # Extract JSON
                text = resp.content
                fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
                json_str = fenced.group(1) if fenced else text[text.find("{"):text.rfind("}")+1]
                return JudgeOutput.model_validate(json.loads(json_str))

        return HFJudgeWrapper()

    raise ValueError(f"Unknown ACTIVE_MODEL='{provider}'")


def score_answer(
    question_prompt: str,
    competency: str,
    expected_points: List[str],
    red_flags: List[str],
    candidate_answer: str,
) -> JudgeOutput:
    """Score one answer with the judge LLM."""
    chain = _get_judge_llm()
    return chain.invoke({
        "question_prompt": question_prompt,
        "competency": competency,
        "expected_points": "\n".join(f"- {p}" for p in expected_points),
        "red_flags": "\n".join(f"- {r}" for r in red_flags) if red_flags else "None specified",
        "candidate_answer": candidate_answer,
    })
