from typing import List, Optional
from pydantic import BaseModel, Field


class CompetencyWeight(BaseModel):
    id: str = Field(description="Competency ID e.g. 'technical_depth'")
    weight: float = Field(description="Weight between 0.0 and 1.0")


class BlueprintRequest(BaseModel):
    job_title: str
    team_context: Optional[str] = None
    target_level: str
    time_budget_min: int = 30
    domain_pack: Optional[str] = None
    candidate_name: Optional[str] = None
    must_haves: List[str]
    expectations: str
    competencies: List[CompetencyWeight]
    job_description: Optional[str] = None
