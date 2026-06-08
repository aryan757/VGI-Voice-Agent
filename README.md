# AI Voice Interviewer — Blueprint Generator

A single **FastAPI** service that powers the three LLM-driven stages of an AI voice
interview. Give it a job opening and a candidate's resume, and it produces a complete,
structured interview plan — then scores answers live with an LLM-as-judge and decides
when to dig deeper with follow-ups.

It is **provider-agnostic**: the same code runs against **Claude**, **OpenAI**, or
**HuggingFace** models, selected by a single environment variable.

---

## Table of contents

- [What it does](#what-it-does)
- [Architecture at a glance](#architecture-at-a-glance)
- [Requirements](#requirements)
- [Setup](#setup)
- [Configuration](#configuration)
- [Running the service](#running-the-service)
- [Quick smoke tests](#quick-smoke-tests)
- [API reference & examples](#api-reference--examples)
  - [Health](#1-health-check)
  - [Blueprint Generator](#2-blueprint-generator)
  - [Questions API](#3-questions-api)
  - [Answers API](#4-answers-api)
- [End-to-end walkthrough](#end-to-end-walkthrough)
- [Knowledge base](#knowledge-base)
- [Project layout](#project-layout)
- [Extending](#extending)
- [Troubleshooting](#troubleshooting)

---

## What it does

The service exposes three stages of the interview lifecycle. Each endpoint is
**stateless** — the client holds the state and passes it back on the next call.

| Stage | Endpoint | Input | Output |
|-------|----------|-------|--------|
| **1. Blueprint Generator** | `POST /api/v1/blueprint/generate` | Recruiter requirements + resume file (PDF/DOCX/TXT) | A structured `InterviewPlan` (scripts, topics, a flat `questions[]` array, scoring rubric) |
| **2. Questions API** | `POST /api/v1/questions/from-plan` | A full `InterviewPlan` | The flat list of questions + follow-ups |
| **3. Answers API** | `POST /api/v1/answers/score` | One `Question` + the candidate's answer | A score (1.0–5.0), rationale, and the next follow-up (if needed) |

---

## Architecture at a glance

```
                        ┌─────────────────────────────────────┐
   recruiter input +    │  POST /api/v1/blueprint/generate     │
   resume file  ───────►│  blueprint.py → blueprint_service    │──► InterviewPlan JSON
                        │   ├─ resume_parser  (file → text)    │
                        │   ├─ knowledge_base (role → YAML)    │
                        │   └─ models/factory → LLM provider   │
                        └─────────────────────────────────────┘
                                        │ (client keeps the plan)
                                        ▼
                        ┌─────────────────────────────────────┐
   InterviewPlan ──────►│  POST /api/v1/questions/from-plan    │──► questions[]
                        │  questions.py → questions_service    │
                        └─────────────────────────────────────┘
                                        │ (ask a question, collect answer)
                                        ▼
                        ┌─────────────────────────────────────┐
   Question + answer ──►│  POST /api/v1/answers/score          │──► ScoreResult
                        │  answers.py → answers_service        │    (+ next follow-up)
                        │   └─ rubrics/judge  (LLM-as-judge)   │
                        └─────────────────────────────────────┘
```

All three flows share **one provider abstraction**, chosen by the `ACTIVE_MODEL`
environment variable. The blueprint model and the judge are selected independently but
always resolve to the same provider.

---

## Requirements

- **Python 3.10+**
- An API key/token for whichever provider you select via `ACTIVE_MODEL`:
  - `claude`  → `ANTHROPIC_API_KEY`
  - `openai`  → `OPENAI_API_KEY`
  - `huggingface` → `HUGGINGFACE_API_TOKEN`

> The pinned dependency versions in `requirements.txt` can conflict with newer global
> `langchain`/`pydantic` tooling. **Use a virtual environment.**

---

## Setup

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create your .env from the template
cp .env.example .env

# 4. Open .env and add a real API key for your chosen provider
```

---

## Configuration

Configuration lives in `.env` (read by `app/core/config.py` via `pydantic-settings`;
unknown keys are ignored). Start from `.env.example`:

```env
# ── Provider selection ──────────────────────────────
ACTIVE_MODEL=claude                  # claude | openai | huggingface

# ── Claude ──────────────────────────────────────────
ANTHROPIC_API_KEY=sk-ant-your-key-here
CLAUDE_MODEL=claude-opus-4-6

# ── OpenAI ──────────────────────────────────────────
OPENAI_API_KEY=sk-your-key-here
OPENAI_MODEL=gpt-4o

# ── HuggingFace ─────────────────────────────────────
HUGGINGFACE_API_TOKEN=hf_your-token-here
HUGGINGFACE_MODEL=mistralai/Mistral-7B-Instruct-v0.2

# ── App ─────────────────────────────────────────────
APP_ENV=development
APP_DEBUG=true
```

### Tunable knobs (defaults in `app/core/config.py`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `ACTIVE_MODEL` | `claude` | Which LLM provider all endpoints use |
| `SUPPORTED_ROLES` | `software_engineer`, `ai_engineer`, `system_designer`, `machine_learning_engineer` | Roles with a knowledge-base pack |
| `TOTAL_QUESTIONS` | `10` | Total questions per interview, distributed across competencies by weight |
| `MAX_FOLLOWUPS_PER_QUESTION` | `2` | Hard cap on follow-ups per main question |
| `SCORE_THRESHOLD` | `3.5` | Score (out of 5.0 ≈ 70%) at/above which follow-ups are skipped |

> To change `SUPPORTED_ROLES`, `TOTAL_QUESTIONS`, etc., set them as overrides in `.env`
> or edit `config.py`.

---

## Running the service

```bash
# Development with hot reload
uvicorn app.main:app --reload

# Then open the interactive docs:
#   http://localhost:8000/docs        (Swagger UI)
#   http://localhost:8000/redoc       (ReDoc)
```

The server listens on `http://localhost:8000` by default.

---

## Quick smoke tests

These verify wiring **without** starting a server or needing an API key:

```bash
# Confirm imports + routes load
python -c "from app.main import app; print([r.path for r in app.routes if hasattr(r,'path')])"

# Confirm config + knowledge-base wiring (no API key required)
python -c "from app.knowledge_base.loader import load_pack; print(load_pack('Senior Software Engineer')['role'])"

# Health check (server must be running) — echoes the active model + KB/scoring settings
curl localhost:8000/health
```

---

## API reference & examples

Base URL for all examples: `http://localhost:8000`

### 1. Health check

```
GET /health
```

**Example**

```bash
curl http://localhost:8000/health
```

**Response**

```json
{
  "status": "ok",
  "active_model": "claude",
  "supported_roles": [
    "software_engineer",
    "ai_engineer",
    "system_designer",
    "machine_learning_engineer"
  ],
  "total_questions": 10,
  "score_threshold": 3.5
}
```

---

### 2. Blueprint Generator

```
POST /api/v1/blueprint/generate
Content-Type: multipart/form-data
```

Takes recruiter requirements + a resume file and returns a full `InterviewPlan`.

> **Form-data quirk:** `must_haves` and `competencies` are **JSON strings** inside the
> multipart form (nested objects aren't supported natively in form-data). They are parsed
> server-side. The other two endpoints take plain JSON bodies and have no such quirk.

#### Form fields

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `resume` | file | ✅ | PDF, DOCX, or TXT |
| `job_title` | string | ✅ | e.g. `Senior Software Engineer` (seniority prefix is normalized) |
| `target_level` | string | ✅ | `junior` \| `mid` \| `senior` \| `staff` |
| `time_budget_min` | int | — | Default `30` |
| `team_context` | string | — | Free text about the team |
| `domain_pack` | string | — | Force a specific KB pack |
| `candidate_name` | string | — | Used in the opening script |
| `expectations` | string | ✅ | What a strong hire looks like |
| `must_haves` | JSON string | ✅ | e.g. `["Python","Distributed systems"]` |
| `competencies` | JSON string | ✅ | e.g. `[{"id":"technical_depth","weight":0.4}]` |
| `job_description` | string | — | Full JD text |

#### Example (curl)

```bash
curl -X POST http://localhost:8000/api/v1/blueprint/generate \
  -F "resume=@./resume.pdf" \
  -F "job_title=Senior Software Engineer" \
  -F "target_level=senior" \
  -F "time_budget_min=45" \
  -F "team_context=Payments platform team, 6 engineers" \
  -F "candidate_name=Jane Doe" \
  -F "expectations=Owns services end-to-end, strong on distributed systems and code quality" \
  -F 'must_haves=["Python","Distributed systems","API design"]' \
  -F 'competencies=[{"id":"technical_depth","weight":0.4},{"id":"system_design","weight":0.35},{"id":"communication","weight":0.25}]'
```

#### Example response (truncated)

```json
{
  "role": "Software Engineer",
  "target_level": "senior",
  "time_budget_min": 45,
  "opening_script": "Hi Jane, thanks for joining. Over the next 45 minutes we'll focus on...",
  "resume_profile": {
    "years_experience": 7,
    "current_role": "Backend Engineer at Acme",
    "skills": ["Python", "Kafka", "PostgreSQL"],
    "claims": [
      { "id": "c1", "text": "Scaled service to 5k TPS", "type": "scale", "verify": true }
    ],
    "anomalies": []
  },
  "topics": [
    {
      "id": "t1",
      "competency": "technical_depth",
      "weight": 0.4,
      "goal": "Probe depth on the candidate's distributed-systems work",
      "seed_questions": ["Walk me through how you scaled your service to 5k TPS."],
      "resume_hooks": ["c1 (5k TPS)"],
      "kb_refs": ["q_idempotency", "rubric:technical_depth"],
      "evidence_bar": "Explains bottleneck analysis, caching, and trade-offs concretely",
      "max_followups": 2,
      "time_budget_min": 18
    }
  ],
  "review_items": [],
  "questions": [
    {
      "id": "q1",
      "competency": "technical_depth",
      "weight": 0.4,
      "difficulty": "advanced",
      "prompt": "You mentioned scaling a service to 5k TPS — what was the bottleneck and how did you find it?",
      "expected_answer_points": [
        "Identifies the bottleneck via metrics/profiling",
        "Describes a concrete mitigation (caching, sharding, async)",
        "Discusses trade-offs"
      ],
      "red_flags": ["Vague hand-waving", "No measurement mentioned"],
      "followups": [
        "How did you measure the improvement?",
        "What would you do differently today?"
      ],
      "resume_hook": "c1"
    }
  ],
  "closing_script": "Thanks Jane — that's everything from my side. Do you have questions for me?",
  "scoring_rubric_ref": "software-engineering-v1"
}
```

> **Tip:** Save this response to a file — you feed it straight into the next two endpoints.
> ```bash
> curl ... -o plan.json
> ```

---

### 3. Questions API

```
POST /api/v1/questions/from-plan
Content-Type: application/json
```

Stateless passthrough — flattens a plan into its deterministic list of questions.

#### Request body

```json
{ "plan": { /* the full InterviewPlan from /blueprint/generate */ } }
```

#### Example

```bash
# plan.json must wrap the plan under a "plan" key, e.g.:
#   { "plan": <InterviewPlan> }
curl -X POST http://localhost:8000/api/v1/questions/from-plan \
  -H "Content-Type: application/json" \
  -d @questions_request.json
```

Build `questions_request.json` from a saved plan:

```bash
# if you saved the blueprint to plan.json:
jq '{plan: .}' plan.json > questions_request.json
```

#### Response

```json
{
  "total": 10,
  "questions": [
    {
      "id": "q1",
      "competency": "technical_depth",
      "weight": 0.4,
      "difficulty": "advanced",
      "prompt": "You mentioned scaling a service to 5k TPS — what was the bottleneck and how did you find it?",
      "expected_answer_points": ["..."],
      "red_flags": ["..."],
      "followups": ["..."],
      "resume_hook": "c1"
    }
  ]
}
```

---

### 4. Answers API

```
POST /api/v1/answers/score
Content-Type: application/json
```

Scores **one** answer with an LLM-as-judge and decides whether a follow-up is needed.
Stateless: you send the full `Question` object each time.

#### Request body

| Field | Type | Notes |
|-------|------|-------|
| `question` | `Question` | The full question object that was asked |
| `candidate_answer` | string | The candidate's verbatim answer |
| `followup_index` | int \| null | `null` for the main question; `0`, `1`, … if answering a follow-up |

#### Example

```bash
curl -X POST http://localhost:8000/api/v1/answers/score \
  -H "Content-Type: application/json" \
  -d '{
    "question": {
      "id": "q1",
      "competency": "technical_depth",
      "weight": 0.4,
      "difficulty": "advanced",
      "prompt": "You mentioned scaling a service to 5k TPS — what was the bottleneck and how did you find it?",
      "expected_answer_points": [
        "Identifies the bottleneck via metrics/profiling",
        "Describes a concrete mitigation",
        "Discusses trade-offs"
      ],
      "red_flags": ["Vague hand-waving", "No measurement mentioned"],
      "followups": [
        "How did you measure the improvement?",
        "What would you do differently today?"
      ],
      "resume_hook": "c1"
    },
    "candidate_answer": "We were CPU-bound on JSON serialization. I profiled with py-spy, switched to orjson, and added a Redis read-through cache, which cut p99 latency in half.",
    "followup_index": null
  }'
```

#### Response

```json
{
  "score": 4.2,
  "score_percentage": 84.0,
  "rationale": "Identified the bottleneck via profiling and described concrete, measured mitigations.",
  "matched_points": [
    "Identifies the bottleneck via metrics/profiling",
    "Describes a concrete mitigation"
  ],
  "missed_points": ["Discusses trade-offs"],
  "red_flags_triggered": [],
  "needs_followup": false,
  "next_followup": null,
  "next_followup_index": null
}
```

#### How follow-ups work

- Score is on a **1.0–5.0** scale.
- If `score >= SCORE_THRESHOLD` (default **3.5 ≈ 70%**) → `needs_followup: false`, you move on.
- If `score < SCORE_THRESHOLD` **and** follow-ups remain (under `MAX_FOLLOWUPS_PER_QUESTION`)
  → `needs_followup: true`, and `next_followup` / `next_followup_index` tell you what to ask
  next. Send the next answer back with that `followup_index`.

> **Dynamic follow-ups (Phase 3):** `next_followup` is now **generated live** by an extra
> LLM call (same provider as the judge) that sees the original question, the expected
> points, the candidate's actual answer, and exactly what they matched/missed. It produces
> a targeted follow-up that references what the candidate said and steers them toward their
> specific gap — instead of returning a canned string. The static `followups` array in the
> `Question`/YAML packs is **no longer used at runtime** (it remains as reference material
> for pack authors). If generation fails, the response simply continues without a follow-up.

Level → difficulty mapping is fixed: `junior→easy`, `mid→medium`, `senior/staff→advanced`.

---

## End-to-end walkthrough

```bash
# 0. Start the server (separate terminal)
uvicorn app.main:app --reload

# 1. Generate the blueprint from a resume + requirements → save it
curl -s -X POST http://localhost:8000/api/v1/blueprint/generate \
  -F "resume=@./resume.pdf" \
  -F "job_title=Senior Software Engineer" \
  -F "target_level=senior" \
  -F "expectations=Strong distributed-systems engineer" \
  -F 'must_haves=["Python","Distributed systems"]' \
  -F 'competencies=[{"id":"technical_depth","weight":0.6},{"id":"communication","weight":0.4}]' \
  -o plan.json

# 2. Get the flat question list
jq '{plan: .}' plan.json > questions_request.json
curl -s -X POST http://localhost:8000/api/v1/questions/from-plan \
  -H "Content-Type: application/json" -d @questions_request.json | jq

# 3. Ask question q1, then score the candidate's answer
#    (extract one question object and attach the answer)
jq '{question: .questions[0], candidate_answer: "We profiled with py-spy and added caching.", followup_index: null}' \
  plan.json > answer_request.json
curl -s -X POST http://localhost:8000/api/v1/answers/score \
  -H "Content-Type: application/json" -d @answer_request.json | jq

# 4. If needs_followup is true, ask next_followup and repeat step 3
#    with followup_index set to next_followup_index.
```

---

## Knowledge base

`app/knowledge_base/packs/*.yaml` holds one domain pack per role — competencies, scoring
rubrics, and a question bank at easy/medium/advanced difficulty, plus generic fallbacks.

- `loader.py:load_pack()` normalizes a free-text `job_title` and resolves it to a pack,
  caching results in memory.
- The pack is injected into the blueprint prompt as YAML and treated as the **source of
  truth**, with recruiter inputs as refinements on top.
- A missing pack is **not an error** — `load_pack` returns `None` and the LLM falls back
  to general knowledge.

#### Role matching strategy (Phase 3)

`load_pack(role, resume_text=None)` resolves a free-text title to a pack in two passes:

1. **Keyword matching (free, first pass)** — strips seniority prefixes, then checks an
   alias table (`developer → software_engineer`, `llm_engineer → ai_engineer`, …), exact
   match, substring match, and word-overlap against `SUPPORTED_ROLES`.
2. **AI classification (fallback)** — if keyword matching fails *and* `resume_text` is
   available, one small, fast LLM call (`role_classifier.py`, same provider as
   `ACTIVE_MODEL`) picks the best role from `SUPPORTED_ROLES` using the title **plus** a
   summary of the resume to disambiguate. So `"AI guy"` + a PyTorch/LangChain resume →
   `ai_engineer`, while `"developer"` + a Java/Spring resume → `software_engineer`. If
   nothing fits, it returns `none` and the flow proceeds with no pack.

Bundled packs:

```
software_engineer.yaml
ai_engineer.yaml
system_designer.yaml
machine_learning_engineer.yaml
```

**Adding a role** = drop a new YAML in `packs/` and add its name to `SUPPORTED_ROLES`
in `config.py`.

---

## Project layout

```
app/
├── main.py                     # FastAPI app + router wiring + /health
├── core/config.py              # pydantic-settings (.env) — all knobs
├── api/v1/
│   ├── blueprint.py            # multipart form parsing → blueprint_service
│   ├── questions.py            # JSON body → questions_service
│   └── answers.py              # JSON body → answers_service
├── services/
│   ├── blueprint_service.py    # orchestrates resume + KB + model
│   ├── questions_service.py    # returns plan.questions as-is
│   └── answers_service.py      # follow-up advancement logic
├── models/                     # provider abstraction (blueprint side)
│   ├── factory.py              # picks model from ACTIVE_MODEL
│   ├── base.py                 # BaseBlueprintModel
│   ├── claude_model.py / openai_model.py / huggingface_model.py
│   └── prompts.py              # shared SYSTEM/HUMAN blueprint prompts
├── rubrics/                    # provider abstraction (judge side)
│   ├── judge.py                # LLM-as-judge + dynamic follow-up generation
│   └── prompts.py              # judge + follow-up prompts
├── knowledge_base/
│   ├── loader.py               # role → YAML pack (keyword match + AI fallback + cache)
│   ├── role_classifier.py      # LLM-based role classification (keyword fallback)
│   └── packs/*.yaml            # one domain pack per role
├── schemas/
│   ├── blueprint_request.py    # recruiter INPUT contract
│   ├── interview_plan.py       # blueprint LLM OUTPUT contract
│   └── answer.py               # answers API contract
├── questions/
│   ├── distributor.py          # largest-remainder distribution (not in main flow)
│   └── generator.py
└── utils/resume_parser.py      # PDF/DOCX/TXT → text
```

---

## Extending

**Add an LLM provider** — there are two parallel selectors, edit both:
1. Subclass `BaseBlueprintModel` (in `app/models/`), implement
   `generate_plan(self, request, resume_text, pack=None)`.
2. Register it in `app/models/factory.py:get_blueprint_model()`.
3. Add the matching branch in `app/rubrics/judge.py:_get_judge_llm()`.

> Structured output is provider-specific: Claude/OpenAI use LangChain's
> `.with_structured_output(..., method="json_schema")`; HuggingFace appends a JSON-only
> instruction and validates manually. Schema changes touch all three paths — the HF path
> is the fragile one.

**Add a role** — add a YAML pack in `app/knowledge_base/packs/` and the role name to
`SUPPORTED_ROLES` in `config.py`.

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---------|--------------------|
| `422 Invalid JSON in must_haves or competencies` | Those two fields must be **JSON strings** in the form-data. Check quoting. |
| Import / dependency conflicts on install | Use a fresh **virtualenv** — pinned versions clash with global langchain/pydantic. |
| Auth / 401 from the model | Missing or wrong key for the selected `ACTIVE_MODEL` in `.env`. |
| Empty/garbled resume parsing | Confirm the file is a real PDF/DOCX/TXT; scanned-image PDFs have no extractable text. |
| Plan ignores the knowledge base | Keyword matching missed and the AI classifier returned `none` (or the resume had no extractable text to disambiguate). Check `/health`, pass a clearer `job_title`/`domain_pack`, or confirm the resume parses. |

---

> **Specs:** `Blueprint_generator.md` (Phase 1), `Blueprint_generator_phase2.md`
> (Phase 2 — knowledge base, questions API, answers API), and
> `Blueprint_generator_phase3.md` (Phase 3 — AI role matching, dynamic follow-ups) are the
> source of truth for intended behavior. Re-read them before structural changes.
