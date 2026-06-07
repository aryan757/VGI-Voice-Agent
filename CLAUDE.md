# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A single FastAPI service backing an **AI Voice Interviewer**. It exposes three LLM-powered stages of the interview lifecycle:

1. **Blueprint Generator** (`/api/v1/blueprint/generate`) — recruiter job requirements + a candidate resume file (PDF/DOCX/TXT) → a structured `InterviewPlan` JSON, including a flat `questions[]` array.
2. **Questions API** (`/api/v1/questions/from-plan`) — flattens a plan into a deterministic list of questions + follow-ups. Stateless passthrough.
3. **Answers API** (`/api/v1/answers/score`) — scores one candidate answer with LLM-as-judge and decides whether a follow-up is needed. Stateless.

`Blueprint_generator.md` is the original Phase 1 build spec; `Blueprint_generator_phase2.md` is the Phase 2 spec that added the knowledge base, questions API, and answers API. Re-read the relevant spec before making structural changes — they are the source of truth for intended behavior.

## Commands

```bash
# Install deps (prefer a venv — pinned versions conflict with newer global langchain/pydantic tooling)
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

# Configure: copy and add a real ANTHROPIC_API_KEY
cp .env.example .env

# Run (hot reload)
uvicorn app.main:app --reload   # http://localhost:8000/docs

# Smoke test that imports + routes load without starting a server
python -c "from app.main import app; print([r.path for r in app.routes if hasattr(r,'path')])"

# Confirm config + KB wiring without an API key
python -c "from app.knowledge_base.loader import load_pack; print(load_pack('Senior AI Engineer')['role'])"

# Health check (echoes the active model + KB/scoring settings)
curl localhost:8000/health
```

There is no test suite, linter, or build step configured.

## Architecture

### Three request flows, one provider abstraction

All three endpoints route through `app/main.py` and share the same LLM provider, selected by the `ACTIVE_MODEL` env var (`claude` / `openai` / `huggingface`).

**Blueprint flow** (one direction, trace a change by following it):
`api/v1/blueprint.py` (HTTP/form parsing) → `services/blueprint_service.py` (orchestration) → `utils/resume_parser.py` (file → text) + `knowledge_base/loader.py` (role → YAML pack) + `models/factory.py` → a concrete `BaseBlueprintModel` → `models/prompts.py` (prompt) → LLM → `InterviewPlan`.

**Answers flow:**
`api/v1/answers.py` → `services/answers_service.py` → `rubrics/judge.py` (LLM-as-judge, provider-matched) → `ScoreResult`.

**Questions flow:**
`api/v1/questions.py` → `services/questions_service.py` → returns `plan.questions` as-is.

### Key design points that span files

- **Provider abstraction (two parallel selectors).** `models/factory.py:get_blueprint_model()` picks the blueprint model; `rubrics/judge.py:_get_judge_llm()` independently builds the judge with the *same* provider. Both read `ACTIVE_MODEL` and both lazy-import the SDK so only the selected provider must be importable at runtime. **Adding a provider means editing both selectors.** To add one: subclass `BaseBlueprintModel`, implement `generate_plan`, register it in the factory, and add the matching branch in `_get_judge_llm()`.

- **Structured output is provider-specific.** Claude and OpenAI use LangChain's `.with_structured_output(..., method="json_schema")` so the SDK enforces the schema (`InterviewPlan` for blueprints, `JudgeOutput` for scoring). HuggingFace has no structured-output support, so both `huggingface_model.py` and the HF branch of `judge.py` append a JSON-only instruction, then manually extract and validate JSON. Schema changes affect all three providers, but the HF paths are the fragile ones.

- **Knowledge base enriches weak recruiter input.** `knowledge_base/packs/*.yaml` holds one domain pack per role (competencies + rubrics + a question bank at easy/medium/advanced + generic fallbacks). `loader.py:load_pack()` normalizes a free-text `job_title` (strips seniority prefixes, fuzzy-matches `SUPPORTED_ROLES`) and caches results in memory. The pack is passed into the prompt as YAML and the system prompt treats it as the *source of truth*, with recruiter inputs as refinements on top. A missing pack is not an error — `load_pack` returns `None` and the LLM falls back to general knowledge. **Adding a role = adding a YAML file in `packs/` and the role name to `SUPPORTED_ROLES` in `config.py`.**

- **Questions are generated up-front, not lazily.** The `questions[]` array is part of the `InterviewPlan` the blueprint LLM returns — the system prompt instructs it to distribute questions across competencies proportionally to weight (total = `TOTAL_QUESTIONS`). `questions/distributor.py` implements the same largest-remainder math for any non-LLM use (testing/caching); it is not wired into the main flow today.

- **Shared blueprint prompt, two assembly paths.** `models/prompts.py` holds the single `SYSTEM_PROMPT`/`HUMAN_PROMPT_TEMPLATE` and `build_prompt_vars(request, resume_text, pack=None)`. Claude/OpenAI consume them via the `BLUEPRINT_PROMPT` `ChatPromptTemplate`; HuggingFace formats the raw template strings directly. The system prompt encodes the product's fairness/structure rules (same weights & rubric per role, no protected-attribute probes, measurable evidence bars, resume-claim hooks, time-budget math, proportional question distribution) — treat it as business logic, not boilerplate. The judge has its own prompt pair in `rubrics/prompts.py`.

- **Stateless answers + level/score conventions (locked).** The answers API stores nothing — the client sends the full `Question` object back each call. Level→difficulty mapping is fixed (`junior→easy`, `mid→medium`, `senior/staff→advanced`). Scoring is 1.0–5.0; `SCORE_THRESHOLD` (3.5 = 70%) decides follow-ups, capped at `MAX_FOLLOWUPS_PER_QUESTION`. These knobs live in `config.py`; the follow-up advancement logic is in `answers_service.py`.

- **`generate_plan` signature is backward-compatible.** `pack: Optional[dict] = None` is intentional — older callers and all three model subclasses must keep accepting it.

### Schema groups — don't conflate them

- `schemas/blueprint_request.py` — recruiter *input* (`BlueprintRequest`, `CompetencyWeight`).
- `schemas/interview_plan.py` — the blueprint LLM *output* contract (`InterviewPlan` with nested `ResumeProfile`, `Topic`, `ReviewItem`, and `Question`). `topics` and `questions` are **both** present and serve different purposes — topics structure the interview, questions are the flat askable list.
- `schemas/answer.py` — answers API contract (`AnswerSubmission`, `ScoreResult`); it imports `Question` from `interview_plan.py`.
- `rubrics/judge.py:JudgeOutput` — the constrained output the judge LLM returns, mapped into `ScoreResult` by `answers_service.py`.

The blueprint endpoint returns `plan.model_dump()`.

### Form-data quirk

`must_haves` and `competencies` arrive as JSON *strings* in multipart form-data (nested objects aren't supported natively), and are parsed/validated in `api/v1/blueprint.py` before building `BlueprintRequest`. The questions/answers endpoints take raw JSON bodies, so they have no such quirk.

### Config

`core/config.py` `settings` (pydantic-settings) reads `.env` with `extra="ignore"`. `ACTIVE_MODEL` is the main switch (default `claude`). Phase 2 added `SUPPORTED_ROLES`, `TOTAL_QUESTIONS`, `MAX_FOLLOWUPS_PER_QUESTION`, and `SCORE_THRESHOLD`.
