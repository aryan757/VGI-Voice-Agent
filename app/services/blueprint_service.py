from fastapi import UploadFile, HTTPException

from app.models.factory import get_blueprint_model
from app.knowledge_base.loader import load_pack
from app.schemas.blueprint_request import BlueprintRequest
from app.schemas.interview_plan import InterviewPlan
from app.utils.resume_parser import extract_resume_text


async def generate_blueprint(
    request: BlueprintRequest,
    resume_file: UploadFile,
) -> InterviewPlan:

    resume_text = await extract_resume_text(resume_file)

    if not resume_text.strip():
        raise HTTPException(
            status_code=422,
            detail="Could not extract text from resume. Check it is not a scanned image.",
        )

    # Load the domain pack for this role (if available)
    pack = load_pack(request.job_title)

    model = get_blueprint_model()

    try:
        plan = model.generate_plan(
            request=request,
            resume_text=resume_text,
            pack=pack,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Blueprint generation failed: {str(exc)}",
        )

    return plan
