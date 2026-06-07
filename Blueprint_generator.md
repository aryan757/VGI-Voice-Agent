# Blueprint Generator — Full Build Instructions for Claude Code

Build a complete **Blueprint Generator** FastAPI service. This is the pre-interview LLM step of an AI Voice Interviewer system. It takes a recruiter's job requirements + a candidate resume and returns a structured `InterviewPlan` JSON.

---

## Exact folder structure to create

```
app/
├── __init__.py
├── main.py
├── api/
│   ├── __init__.py
│   └── v1/
│       ├── __init__.py
│       └── blueprint.py
├── core/
│   ├── __init__.py
│   └── config.py
├── models/
│   ├── __init__.py
│   ├── base.py
│   ├── prompts.py
│   ├── claude_model.py
│   ├── openai_model.py
│   ├── huggingface_model.py
│   └── factory.py
├── schemas/
│   ├── __init__.py
│   ├── blueprint_request.py
│   └── interview_plan.py
├── services/
│   ├── __init__.py
│   └── blueprint_service.py
└── utils/
    ├── __init__.py
    └── resume_parser.py
requirements.txt
.env.example
```

---

## File contents — write each file exactly as shown

---

### `requirements.txt`

```
fastapi==0.115.5
uvicorn[standard]==0.32.1
python-multipart==0.0.12
langchain==0.3.14
langchain-core==0.3.29
langchain-anthropic==0.3.1
langchain-openai==0.3.0
langchain-huggingface==0.1.2
langchain-community==0.3.14
pypdf==5.1.0
python-docx==1.1.2
pydantic==2.10.3
pydantic-settings==2.6.1
python-dotenv==1.0.1
```

---

### `.env.example`

```
ACTIVE_MODEL=claude
ANTHROPIC_API_KEY=sk-ant-your-key-here
CLAUDE_MODEL=claude-opus-4-6
OPENAI_API_KEY=sk-your-key-here
OPENAI_MODEL=gpt-4o
HUGGINGFACE_API_TOKEN=hf_your-token-here
HUGGINGFACE_MODEL=mistralai/Mistral-7B-Instruct-v0.2
APP_ENV=development
APP_DEBUG=true
```

---

### `app/__init__.py`

```python
# app
```

---

### `app/main.py`

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.blueprint import router as blueprint_router
from app.core.config import settings

app = FastAPI(
    title="AI Voice Interviewer — Blueprint Generator",
    version="0.1.0",
    debug=settings.APP_DEBUG,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(blueprint_router, prefix="/api/v1")


@app.get("/health")
def health():
    return {"status": "ok", "active_model": settings.ACTIVE_MODEL}
```

---

### `app/api/__init__.py`

```python
# api
```

---

### `app/api/v1/__init__.py`

```python
# v1
```

---

### `app/api/v1/blueprint.py`

```python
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
```

---

### `app/core/__init__.py`

```python
# core
```

---

### `app/core/config.py`

```python
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "development"
    APP_DEBUG: bool = True

    ACTIVE_MODEL: Literal["claude", "openai", "huggingface"] = "claude"

    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = "claude-opus-4-6"

    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"

    HUGGINGFACE_API_TOKEN: str = ""
    HUGGINGFACE_MODEL: str = "mistralai/Mistral-7B-Instruct-v0.2"


settings = Settings()
```

---

### `app/schemas/__init__.py`

```python
# schemas
```

---

### `app/schemas/blueprint_request.py`

```python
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
```

---

### `app/schemas/interview_plan.py`

```python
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
    closing_script: str = Field(description="Word-for-word closing the AI says at end of interview")
    scoring_rubric_ref: str = Field(description="Reference to domain pack rubric e.g. 'backend-engineering-v3'")
```

---

### `app/models/__init__.py`

```python
# models
```

---

### `app/models/base.py`

```python
from abc import ABC, abstractmethod
from app.schemas.interview_plan import InterviewPlan
from app.schemas.blueprint_request import BlueprintRequest


class BaseBlueprintModel(ABC):

    @abstractmethod
    def generate_plan(
        self,
        request: BlueprintRequest,
        resume_text: str,
    ) -> InterviewPlan:
        """
        Given recruiter request + raw resume text,
        return a fully structured InterviewPlan.
        """
        ...
```

---

### `app/models/prompts.py`

```python
from langchain_core.prompts import ChatPromptTemplate

SYSTEM_PROMPT = """\
You are an expert technical interviewer and hiring strategist.
Your job is to produce a fair, structured, evidence-based Interview Plan \
for a human recruiter who will review and use it to assess a candidate.

## Output contract
Return a single valid JSON object matching the InterviewPlan schema exactly.
No prose before or after — only the JSON object.

## Rules you must follow
1. FAIRNESS: Every candidate for the same role gets the same competency weights, \
evidence bars, and rubric. Personalisation is only allowed in: \
seed questions referencing specific resume claims, opening/closing scripts, \
and review_items for gaps or anomalies.

2. NO PROTECTED ATTRIBUTES: Never write questions or probes about age, gender, \
nationality, religion, disability, marital status, ethnicity, or any legally \
protected characteristic. Employment gap review items may be included but must \
be marked as optional (gently ask only if time allows).

3. EVIDENCE BARS: Set each topic evidence_bar to be specific and measurable. \
Example: "Names >=2 concrete tradeoffs and identifies >=1 failure mode with metrics". \
Never use vague phrases like "good understanding".

4. RESUME HOOKS: Link seed questions to specific resume claims marked as [c1], [c2] etc. \
This makes probing surgical and fair.

5. TIME BUDGET: Topics time_budget_min values must sum to <= (total_time_budget - 3). \
Reserve ~3 min for opening + closing.

6. WEIGHTS: Reflect the recruiter-provided competency weights in each topic weight field. \
All topic weights must sum to ~1.0.

7. OPENING SCRIPT: Warm and professional. Name the candidate if provided. \
Mention the interview focus and duration. Do NOT mention scores or AI.

8. CLOSING SCRIPT: Thank the candidate, invite their questions, \
mention a human recruiter will follow up.

## Resume parsing instructions
From the raw resume text extract:
- years of experience
- current role
- key skills
- verifiable claims (quantified metrics, leadership claims, scope claims) — label each c1, c2, c3...
- anomalies (employment gaps, vague scopes, unexplained transitions) — label each a1, a2...

## Topic generation instructions
Generate one topic per competency with weight > 0.
Order topics by weight descending (heaviest first).
For each topic:
- Write 1-2 seed questions anchored to resume claims where possible
- Set max_followups based on weight: heavy (weight>=0.3) = 3, medium (0.15-0.29) = 2, light (<0.15) = 1
- Set time_budget_min proportional to weight x total interview time
- Set kb_refs to domain pack IDs if provided, else use format "rubric:<competency_id>"
"""

HUMAN_PROMPT_TEMPLATE = """\
## Recruiter inputs

Job title: {job_title}
Team context: {team_context}
Target level: {target_level}
Total interview time: {time_budget_min} minutes
Domain pack: {domain_pack}

Must-haves (non-negotiable):
{must_haves}

Expectations (what success looks like):
{expectations}

Competencies and weights:
{competencies}

Job description:
{job_description}

---

## Candidate resume (raw text)

{resume_text}

---

Now produce the InterviewPlan JSON. Output ONLY the JSON object, nothing else.
"""

BLUEPRINT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", SYSTEM_PROMPT),
    ("human", HUMAN_PROMPT_TEMPLATE),
])


def build_prompt_vars(request, resume_text: str) -> dict:
    must_haves_str = "\n".join(f"- {item}" for item in request.must_haves)
    competencies_str = "\n".join(
        f"- {c.id}: weight={c.weight}" for c in request.competencies
    )
    return {
        "job_title": request.job_title,
        "team_context": request.team_context or "Not specified",
        "target_level": request.target_level,
        "time_budget_min": request.time_budget_min,
        "domain_pack": request.domain_pack or "generic (no pack specified)",
        "must_haves": must_haves_str,
        "expectations": request.expectations,
        "competencies": competencies_str,
        "job_description": request.job_description or "Not provided",
        "resume_text": resume_text,
    }
```

---

### `app/models/claude_model.py`

```python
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
            max_tokens=4096,
        )
        structured_llm = base_llm.with_structured_output(
            InterviewPlan,
            method="json_schema",
        )
        self.chain = BLUEPRINT_PROMPT | structured_llm

    def generate_plan(self, request: BlueprintRequest, resume_text: str) -> InterviewPlan:
        prompt_vars = build_prompt_vars(request, resume_text)
        return self.chain.invoke(prompt_vars)
```

---

### `app/models/openai_model.py`

```python
from langchain_openai import ChatOpenAI

from app.core.config import settings
from app.models.base import BaseBlueprintModel
from app.models.prompts import BLUEPRINT_PROMPT, build_prompt_vars
from app.schemas.blueprint_request import BlueprintRequest
from app.schemas.interview_plan import InterviewPlan


class OpenAIBlueprintModel(BaseBlueprintModel):

    def __init__(self):
        base_llm = ChatOpenAI(
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            temperature=0,
            max_tokens=4096,
        )
        structured_llm = base_llm.with_structured_output(
            InterviewPlan,
            method="json_schema",
        )
        self.chain = BLUEPRINT_PROMPT | structured_llm

    def generate_plan(self, request: BlueprintRequest, resume_text: str) -> InterviewPlan:
        prompt_vars = build_prompt_vars(request, resume_text)
        return self.chain.invoke(prompt_vars)
```

---

### `app/models/huggingface_model.py`

```python
import json
import re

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
            max_new_tokens=4096,
            temperature=0.1,
            task="text-generation",
        )
        self.llm = ChatHuggingFace(llm=endpoint)

    def generate_plan(self, request: BlueprintRequest, resume_text: str) -> InterviewPlan:
        prompt_vars = build_prompt_vars(request, resume_text)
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
```

---

### `app/models/factory.py`

```python
from app.core.config import settings
from app.models.base import BaseBlueprintModel


def get_blueprint_model() -> BaseBlueprintModel:
    provider = settings.ACTIVE_MODEL.lower()

    if provider == "claude":
        from app.models.claude_model import ClaudeBlueprintModel
        return ClaudeBlueprintModel()

    if provider == "openai":
        from app.models.openai_model import OpenAIBlueprintModel
        return OpenAIBlueprintModel()

    if provider == "huggingface":
        from app.models.huggingface_model import HuggingFaceBlueprintModel
        return HuggingFaceBlueprintModel()

    raise ValueError(
        f"Unknown ACTIVE_MODEL='{provider}'. "
        "Valid options: claude | openai | huggingface"
    )
```

---

### `app/services/__init__.py`

```python
# services
```

---

### `app/services/blueprint_service.py`

```python
from fastapi import UploadFile, HTTPException

from app.models.factory import get_blueprint_model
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

    model = get_blueprint_model()

    try:
        plan = model.generate_plan(request=request, resume_text=resume_text)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Blueprint generation failed: {str(exc)}",
        )

    return plan
```

---

### `app/utils/__init__.py`

```python
# utils
```

---

### `app/utils/resume_parser.py`

```python
import io
from fastapi import UploadFile, HTTPException
import pypdf
import docx


async def extract_resume_text(file: UploadFile) -> str:
    raw_bytes = await file.read()
    content_type = file.content_type or ""
    filename = file.filename or ""

    if "pdf" in content_type or filename.endswith(".pdf"):
        return _extract_pdf(raw_bytes)

    if "wordprocessingml" in content_type or filename.endswith(".docx"):
        return _extract_docx(raw_bytes)

    if "text" in content_type or filename.endswith(".txt"):
        return raw_bytes.decode("utf-8", errors="ignore")

    raise HTTPException(
        status_code=400,
        detail=f"Unsupported file type '{filename}'. Please upload PDF, DOCX, or TXT.",
    )


def _extract_pdf(raw: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(raw))
    return "\n".join(page.extract_text() or "" for page in reader.pages).strip()


def _extract_docx(raw: bytes) -> str:
    doc = docx.Document(io.BytesIO(raw))
    return "\n".join(p.text for p in doc.paragraphs).strip()
```

---

## After creating all files

Run these commands in the terminal:

```bash
# Install dependencies
pip install -r requirements.txt

# Copy env file and add your API key
cp .env.example .env

# Start the server
uvicorn app.main:app --reload
```

Then open: http://localhost:8000/docs

---

## How to test in Postman

- Method: `POST`
- URL: `http://localhost:8000/api/v1/blueprint/generate`
- Body: `form-data`

| Key | Type | Value |
|-----|------|-------|
| resume | File | upload a PDF or DOCX resume |
| job_title | Text | Senior Backend Engineer |
| target_level | Text | senior |
| time_budget_min | Text | 30 |
| team_context | Text | Payments Platform (fintech) |
| candidate_name | Text | Priya |
| expectations | Text | Needs someone who has designed high-throughput payment services and can reason about failure modes |
| must_haves | Text | `["Production distributed systems experience","Strong Postgres skills","End-to-end ownership"]` |
| competencies | Text | `[{"id":"technical_depth","weight":0.35},{"id":"ownership","weight":0.25},{"id":"debugging_rigor","weight":0.20},{"id":"communication","weight":0.10},{"id":"role_fit","weight":0.10}]` |

---

## Important notes for Claude Code

1. Create ALL files exactly as shown — do not skip any file including the empty `__init__.py` files.
2. Do NOT flatten the structure — every file must be inside its correct subfolder.
3. The `must_haves` and `competencies` form fields are JSON strings — this is intentional because multipart/form-data does not support nested objects natively.
4. The `ACTIVE_MODEL` env variable controls which LLM provider is used — default is `claude`.
5. Do not add any extra files or modify the schema structure.