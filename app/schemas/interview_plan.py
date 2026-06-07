from __future__ import annotations
from typing import List, Optional
from pydantic import BaseModel, Field


class Topic(BaseModel):
    id: str = Field(description="Unique topic ID e.g. 't1'")
    competency: str = Field(description="Competency this topic probes e.g. 'technical_depth'")
    weight: float = Field(description="Weight of this competency 0.0-1.0")
    goal: str = Field(description="One-sentence goal for this topic")
    seed_questions: List[str] = Field(description="1-3 opening questions referencing resume claims")
    resume_hooks: List[str] = Field(description="Resume claims anchoring this topic e.g. ['c1 (5k TPS)']")
    kb_refs: List[str] = Field(description="Knowledge-base chunk IDs e.g. ['q_idempotency','rubric:technical_depth']")
    evidence_bar: str = Field(description="What the candidate must say to clear the bar")
    max_followups: int = Field(description="Hard cap on follow-up questions for this topic")
    time_budget_min: int = Field(description="Time budget in minutes for this topic")


class ReviewItem(BaseModel):
    type: str = Field(description="Type: employment_gap | claim_mismatch | other")
    ref: str = Field(description="Reference ID from resume e.g. 'a1'")
    note: str = Field(description="Guidance on how/whether to raise this item")


class Question(BaseModel):
    id: str = Field(description="Unique question ID e.g. 'q1'")
    competency: str = Field(description="Competency this question probes")
    weight: float = Field(description="Inherited weight from the topic")
    difficulty: str = Field(description="easy | medium | advanced")
    prompt: str = Field(description="The actual question text to ask the candidate")
    expected_answer_points: List[str] = Field(
        description="Key points a strong answer should cover"
    )
    red_flags: List[str] = Field(
        default_factory=list,
        description="Bad-answer signals to watch for"
    )
    followups: List[str] = Field(
        default_factory=list,
        description="Follow-up questions to ask if main answer is weak"
    )
    resume_hook: Optional[str] = Field(
        default=None,
        description="Resume claim ID this question anchors to, if any"
    )


class ResumeClaim(BaseModel):
    id: str = Field(description="Claim ID e.g. 'c1'")
    text: str = Field(description="Verbatim claim from resume")
    type: str = Field(description="scale | metric | leadership | scope | tech | other")
    verify: bool = Field(description="True if this claim should be actively probed")
    vague: Optional[bool] = Field(default=False, description="True if claim lacks specifics")


class ResumeAnomaly(BaseModel):
    id: str = Field(description="Anomaly ID e.g. 'a1'")
    type: str = Field(description="employment_gap | unexplained_transition | other")
    span: Optional[str] = Field(default=None, description="Date range e.g. '2021-03 to 2022-01'")
    months: Optional[int] = Field(default=None, description="Length in months")
    note: str = Field(description="Brief description of the anomaly")


class ResumeProfile(BaseModel):
    years_experience: int = Field(description="Total years of relevant experience")
    current_role: str = Field(description="Current or most recent job title and company")
    skills: List[str] = Field(description="Key skills and technologies from resume")
    claims: List[ResumeClaim] = Field(description="Verifiable claims extracted from resume")
    anomalies: List[ResumeAnomaly] = Field(description="Gaps or inconsistencies found")


class InterviewPlan(BaseModel):
    role: str = Field(description="Job title being interviewed for")
    target_level: str = Field(description="junior | mid | senior | staff")
    time_budget_min: int = Field(description="Total interview duration in minutes")
    opening_script: str = Field(description="Word-for-word opening the AI says. Name the candidate, mention focus and duration.")
    resume_profile: ResumeProfile = Field(description="Parsed structured version of the candidate resume")
    topics: List[Topic] = Field(description="Ordered interview topics. Weights must sum to ~1.0")
    review_items: List[ReviewItem] = Field(description="Optional items like gaps the AI may gently raise")
    questions: List[Question] = Field(
        description="Flat list of all questions to ask, distributed by competency weight"
    )
    closing_script: str = Field(description="Word-for-word closing the AI says at end of interview")
    scoring_rubric_ref: str = Field(description="Reference to domain pack rubric e.g. 'backend-engineering-v3'")
