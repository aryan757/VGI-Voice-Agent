from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.blueprint import router as blueprint_router
from app.api.v1.questions import router as questions_router
from app.api.v1.answers import router as answers_router
from app.core.config import settings

app = FastAPI(
    title="AI Voice Interviewer — Blueprint Generator",
    version="0.2.0",
    debug=settings.APP_DEBUG,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(blueprint_router, prefix="/api/v1")
app.include_router(questions_router, prefix="/api/v1")
app.include_router(answers_router, prefix="/api/v1")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "active_model": settings.ACTIVE_MODEL,
        "supported_roles": settings.SUPPORTED_ROLES,
        "total_questions": settings.TOTAL_QUESTIONS,
        "score_threshold": settings.SCORE_THRESHOLD,
    }
