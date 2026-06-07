import json
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from app.schemas.blueprint_request import BlueprintRequest, CompetencyWeight
from app.services.blueprint_service import generate_blueprint

router = APIRouter(prefix="/blueprint", tags=["Blueprint Generator"])


@router.post("/generate")
async def generate_blueprint_endpoint(
    resume: UploadFile = File(..., description="Candidate resume — PDF, DOCX, or TXT"),
    job_title: str = Form(...),
    target_level: str = Form(..., description="junior | mid | senior | staff"),
    time_budget_min: int = Form(30),
    team_context: Optional[str] = Form(None),
    domain_pack: Optional[str] = Form(None),
    candidate_name: Optional[str] = Form(None),
    expectations: str = Form(...),
    must_haves: str = Form(..., description='JSON array e.g. ["item1","item2"]'),
    competencies: str = Form(..., description='JSON array e.g. [{"id":"technical_depth","weight":0.35}]'),
    job_description: Optional[str] = Form(None),
):
    try:
        must_haves_list = json.loads(must_haves)
        competencies_list = [CompetencyWeight(**c) for c in json.loads(competencies)]
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid JSON in must_haves or competencies: {exc}",
        )

    request = BlueprintRequest(
        job_title=job_title,
        team_context=team_context,
        target_level=target_level,
        time_budget_min=time_budget_min,
        domain_pack=domain_pack,
        candidate_name=candidate_name,
        must_haves=must_haves_list,
        expectations=expectations,
        competencies=competencies_list,
        job_description=job_description,
    )

    plan = await generate_blueprint(request=request, resume_file=resume)
    return JSONResponse(content=plan.model_dump())
