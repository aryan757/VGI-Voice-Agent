# Blueprint Generator — Phase 3 Upgrade Instructions for Claude Code

This builds on the existing Phase 2 codebase. You are **extending** — do not delete anything unless this document explicitly says "replace".

Read `CLAUDE.md`, `Blueprint_generator.md`, and `Blueprint_generator_phase2.md` before starting.

---

## What's being changed

### Change 1 — AI-based role matching
**Problem:** `loader.py` uses keyword matching to find the right YAML pack. If the recruiter types "developer", "backend guy", "coder", or anything that doesn't substring-match a `SUPPORTED_ROLES` entry, `load_pack()` returns `None` and the knowledge base is completely ignored.

**Fix:** Before falling back to `None`, call the LLM with the job title + a summary of the resume. The LLM picks the best matching role from `SUPPORTED_ROLES`, or returns `"none"` if nothing fits. This means even `"developer"` + a Java/Spring/MySQL resume → LLM says `"software_engineer"` → correct YAML loads.

### Change 2 — Dynamic follow-up questions
**Problem:** Follow-up questions are hardcoded strings in the YAML packs. They fire regardless of what the candidate actually said — a follow-up about "multi-doc queries" fires even if the candidate's weakness was about evaluation, not multi-doc. This feels robotic and unhelpful.

**Fix:** Remove static follow-up usage entirely. When `score < 3.5`, make a second LLM call that sees the original question, the expected answer points, what the candidate said, and what they missed — and generates a targeted follow-up that hints the candidate back toward their specific gaps. Like a real interviewer would.

---

## Design decisions (locked)

- **AI role matching uses the same `ACTIVE_MODEL` provider** — no separate model config.
- **AI role matching is a small, fast call** — short system prompt, expects a single word response. Cost is negligible.
- **AI role matching sees the resume text** — so "developer" + a Java/Spring resume → software_engineer, but "developer" + a PyTorch/LLM resume → ai_engineer. The resume disambiguates.
- **Keyword matching stays as first pass** — if it finds a match, skip the LLM call. LLM is the fallback for ambiguous/vague titles only.
- **Dynamic follow-ups fully replace static ones** — we do NOT fall back to YAML followups. The LLM generates every follow-up based on the actual candidate response.
- **The YAML `followups` field stays in the pack files** — we just don't use it at runtime for the answers API anymore. It serves as reference material for pack authors and can be used by the blueprint prompt as example follow-ups.
- **Max follow-ups per question is still controlled by `MAX_FOLLOWUPS_PER_QUESTION` in config** — dynamic generation doesn't change this cap.
- **Follow-up generation uses the same provider as the judge** — one extra LLM call when score < threshold.

---

## Files to change

```
app/
├── knowledge_base/
│   ├── loader.py                    ← EDIT (add AI fallback)
│   └── role_classifier.py           ← NEW (LLM-based role selection)
├── rubrics/
│   ├── judge.py                     ← EDIT (generate dynamic follow-up)
│   └── prompts.py                   ← EDIT (add FOLLOWUP_PROMPT)
├── services/
│   ├── blueprint_service.py         ← EDIT (pass resume_text to loader)
│   └── answers_service.py           ← EDIT (use dynamic follow-up from judge)
├── schemas/
│   └── answer.py                    ← EDIT (add generated_followup field)
```

---

## Step 1 — Create `app/knowledge_base/role_classifier.py`

This is the new LLM-based role classifier. It receives the job title + a short resume summary and returns the best matching role from `SUPPORTED_ROLES`.

```python
"""
app/knowledge_base/role_classifier.py
──────────────────────────────────────
Uses the active LLM provider to classify a free-text job title
into one of the supported domain pack roles.

Called only when keyword matching in loader.py fails to find a pack.
"""
from typing import Optional
from app.core.config import settings


CLASSIFY_PROMPT = """\
You are a job-role classifier. Given a job title and a candidate's key skills, \
pick the single best matching role from the list below.

## Available roles
{roles_list}

## Rules
- Return ONLY the role ID from the list above (e.g. "software_engineer"). Nothing else.
- If the job title is clearly about backend, frontend, full-stack, web, API, or general \
  software development → return "software_engineer".
- If the job title involves AI, LLM, NLP, RAG, agents, generative AI, prompt engineering → \
  return "ai_engineer".
- If the job title involves system design, architecture, infrastructure, distributed systems, \
  platform engineering → return "system_designer".
- If the job title involves ML, machine learning, data science, model training, MLOps → \
  return "machine_learning_engineer".
- Use the candidate's skills to disambiguate when the title alone is vague. \
  For example: "developer" + skills [Java, Spring, MySQL] → "software_engineer". \
  But "developer" + skills [PyTorch, LangChain, RAG] → "ai_engineer".
- If nothing fits at all, return exactly the word "none".
"""


def classify_role(job_title: str, resume_text: str) -> Optional[str]:
    """
    Call the active LLM to classify a job title into a supported role.
    Returns the role ID string (e.g. "software_engineer") or None.
    """
    provider = settings.ACTIVE_MODEL.lower()

    roles_list = "\n".join(f"- {r}" for r in settings.SUPPORTED_ROLES)

    # Build a short resume summary (first 500 chars) to keep the call fast and cheap
    resume_summary = resume_text[:500].strip() if resume_text else "No resume provided"

    system_msg = CLASSIFY_PROMPT.format(roles_list=roles_list)
    human_msg = f"Job title: {job_title}\nCandidate skills/summary: {resume_summary}"

    try:
        if provider == "claude":
            from langchain_anthropic import ChatAnthropic
            llm = ChatAnthropic(
                model=settings.CLAUDE_MODEL,
                api_key=settings.ANTHROPIC_API_KEY,
                temperature=0,
                max_tokens=50,
            )
        elif provider == "openai":
            from langchain_openai import ChatOpenAI
            llm = ChatOpenAI(
                model=settings.OPENAI_MODEL,
                api_key=settings.OPENAI_API_KEY,
                temperature=0,
                max_tokens=50,
            )
        elif provider == "huggingface":
            from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint
            endpoint = HuggingFaceEndpoint(
                repo_id=settings.HUGGINGFACE_MODEL,
                huggingfacehub_api_token=settings.HUGGINGFACE_API_TOKEN,
                max_new_tokens=50,
                temperature=0.1,
                task="text-generation",
            )
            llm = ChatHuggingFace(llm=endpoint)
        else:
            return None

        from langchain_core.messages import SystemMessage, HumanMessage
        response = llm.invoke([
            SystemMessage(content=system_msg),
            HumanMessage(content=human_msg),
        ])

        result = response.content.strip().lower().replace('"', '').replace("'", "")

        # Validate — must be one of the supported roles or "none"
        if result in settings.SUPPORTED_ROLES:
            return result

        # Try partial match in case LLM returned something close
        for role in settings.SUPPORTED_ROLES:
            if role in result or result in role:
                return role

        return None

    except Exception:
        # If the classification call fails for any reason, silently return None.
        # The system will work without a pack — it just won't have KB questions.
        return None
```

---

## Step 2 — Update `app/knowledge_base/loader.py`

Replace the entire file. The key change: after keyword matching fails, call `classify_role()` as a smart fallback.

```python
"""
app/knowledge_base/loader.py
─────────────────────────────
Loads YAML domain packs from app/knowledge_base/packs/.
Caches results in memory so we don't re-read on every request.

Matching strategy (in order):
  1. Exact match after normalization  (fast, free)
  2. Substring/fuzzy keyword match    (fast, free)
  3. LLM-based role classification    (one small LLM call — only if 1+2 fail)
"""
from pathlib import Path
from typing import Dict, Any, Optional
import yaml

from app.core.config import settings

_PACKS_DIR = Path(__file__).parent / "packs"
_cache: Dict[str, dict] = {}


# ── Aliases for common informal job titles ──────────────────────────
ROLE_ALIASES = {
    "developer": "software_engineer",
    "software_developer": "software_engineer",
    "backend_engineer": "software_engineer",
    "backend_developer": "software_engineer",
    "frontend_engineer": "software_engineer",
    "frontend_developer": "software_engineer",
    "fullstack_engineer": "software_engineer",
    "full_stack_engineer": "software_engineer",
    "web_developer": "software_engineer",
    "sde": "software_engineer",
    "swe": "software_engineer",
    "ml_engineer": "machine_learning_engineer",
    "data_scientist": "machine_learning_engineer",
    "mlops_engineer": "machine_learning_engineer",
    "ai_developer": "ai_engineer",
    "llm_engineer": "ai_engineer",
    "nlp_engineer": "ai_engineer",
    "genai_engineer": "ai_engineer",
    "generative_ai_engineer": "ai_engineer",
    "prompt_engineer": "ai_engineer",
    "architect": "system_designer",
    "system_architect": "system_designer",
    "platform_engineer": "system_designer",
    "infrastructure_engineer": "system_designer",
    "solutions_architect": "system_designer",
}


def _normalize_role(role: str) -> str:
    """Convert 'Senior AI Engineer' → 'ai_engineer' for matching."""
    role = role.lower().strip()
    for prefix in ("senior ", "staff ", "junior ", "mid ", "lead ", "principal ", "sr ", "jr "):
        if role.startswith(prefix):
            role = role[len(prefix):]
    return role.replace(" ", "_").replace("-", "_")


def _try_keyword_match(normalized: str) -> Optional[str]:
    """
    Try to match a normalized role string to a supported role.
    Returns the matched role ID or None.

    Strategy:
      1. Check alias table
      2. Exact match in SUPPORTED_ROLES
      3. Substring match (either direction)
      4. Word overlap match
    """
    # 1. Alias lookup
    if normalized in ROLE_ALIASES:
        return ROLE_ALIASES[normalized]

    # 2. Exact match
    if normalized in settings.SUPPORTED_ROLES:
        return normalized

    # 3. Substring match (either direction)
    for supported in settings.SUPPORTED_ROLES:
        if supported in normalized or normalized in supported:
            return supported

    # 4. Word overlap match
    role_words = set(normalized.split("_"))
    for supported in settings.SUPPORTED_ROLES:
        supported_words = set(supported.split("_"))
        if role_words & supported_words:
            return supported

    return None


def _load_yaml(role_id: str) -> Optional[dict]:
    """Load and cache a YAML pack file by role ID."""
    pack_path = _PACKS_DIR / f"{role_id}.yaml"
    if pack_path.exists():
        with open(pack_path, "r", encoding="utf-8") as f:
            pack = yaml.safe_load(f)
        return pack
    return None


def load_pack(role: str, resume_text: str = None) -> Optional[Dict[str, Any]]:
    """
    Try to load a domain pack for the given role.
    Returns the parsed YAML dict, or None if no matching pack exists.

    Matching order:
      1. Keyword matching (aliases + exact + substring + word overlap) — free
      2. LLM-based classification using job title + resume — one cheap LLM call
    """
    normalized = _normalize_role(role)

    # Check cache first
    cache_key = normalized
    if cache_key in _cache:
        return _cache[cache_key]

    # ── Pass 1: keyword matching (free) ──
    matched_role = _try_keyword_match(normalized)

    if matched_role:
        pack = _load_yaml(matched_role)
        if pack:
            _cache[cache_key] = pack
            return pack

    # ── Pass 2: LLM classification (costs one small call) ──
    if resume_text:
        from app.knowledge_base.role_classifier import classify_role
        ai_matched_role = classify_role(job_title=role, resume_text=resume_text)
        if ai_matched_role:
            pack = _load_yaml(ai_matched_role)
            if pack:
                _cache[cache_key] = pack
                return pack

    return None


def get_level_questions(pack: dict, level: str) -> list:
    """
    Extract the question bank for a specific level from a pack.
    Maps target_level to easy/medium/advanced internally.
    """
    level_map = {
        "junior": "easy",
        "mid": "medium",
        "senior": "advanced",
        "staff": "advanced",
    }
    difficulty = level_map.get(level.lower(), "medium")
    questions = pack.get("question_bank", {}).get(difficulty, [])
    return questions
```

---

## Step 3 — Update `app/services/blueprint_service.py`

The only change: pass `resume_text` to `load_pack()` so the AI classifier can use it.

Replace the entire file:

```python
"""
app/services/blueprint_service.py
──────────────────────────────────
Orchestrates: parse resume → load KB (with AI fallback) → call LLM → return plan.
"""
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

    # Step 1 — extract text from resume
    resume_text = await extract_resume_text(resume_file)

    if not resume_text.strip():
        raise HTTPException(
            status_code=422,
            detail="Could not extract text from resume. Check it is not a scanned image.",
        )

    # Step 2 — load domain pack (keyword match first, then AI classification)
    # Now passes resume_text so the AI classifier can use it to disambiguate
    pack = load_pack(request.job_title, resume_text=resume_text)

    # Step 3 — pick LLM provider and generate the plan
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
```

---

## Step 4 — Update `app/rubrics/prompts.py`

Add the new `FOLLOWUP_PROMPT` template at the bottom of the existing file. Do NOT remove anything already there — the `JUDGE_PROMPT` stays unchanged.

Append this to the end of the file:

```python
# ── Dynamic follow-up generation prompt ─────────────────────────────

FOLLOWUP_SYSTEM_PROMPT = """\
You are an expert technical interviewer conducting a live interview.

The candidate just gave a weak answer. Your job is to generate ONE targeted \
follow-up question that:

1. Acknowledges what the candidate DID say (don't ignore their answer)
2. Gently steers them toward the specific points they MISSED
3. Hints at the direction of the answer without giving it away
4. Feels like a natural conversational follow-up, not a new question
5. Is concise — one or two sentences maximum

## Rules
- Do NOT repeat the original question
- Do NOT ask something completely unrelated to what was missed
- Do NOT be condescending or make the candidate feel bad
- DO reference something specific from their answer to build on
- DO target the most important missed point (not all of them)

Return ONLY the follow-up question text. No quotes, no preamble, no explanation.
"""

FOLLOWUP_HUMAN_TEMPLATE = """\
## Original question asked
{question_prompt}

## Key points the answer should have covered
{expected_points}

## What the candidate actually said
{candidate_answer}

## Points they covered
{matched_points}

## Points they missed
{missed_points}

## Red flags found in their answer
{red_flags}

---

Generate one follow-up question that gently steers them toward the most \
important thing they missed. Return ONLY the question text.
"""

FOLLOWUP_PROMPT = ChatPromptTemplate.from_messages([
    ("system", FOLLOWUP_SYSTEM_PROMPT),
    ("human", FOLLOWUP_HUMAN_TEMPLATE),
])
```

---

## Step 5 — Update `app/rubrics/judge.py`

Add a new function `generate_dynamic_followup()` at the bottom of the file. Do NOT modify the existing `score_answer()` or `_get_judge_llm()` functions — they stay as-is.

Append this to the end of the file:

```python
def _get_followup_llm():
    """
    Build a followup-generation LLM. Same provider as the judge.
    Returns a chain that produces a plain string (the follow-up question).
    """
    from app.rubrics.prompts import FOLLOWUP_PROMPT

    provider = settings.ACTIVE_MODEL.lower()

    if provider == "claude":
        from langchain_anthropic import ChatAnthropic
        llm = ChatAnthropic(
            model=settings.CLAUDE_MODEL,
            api_key=settings.ANTHROPIC_API_KEY,
            temperature=0.3,  # slight creativity for natural follow-ups
            max_tokens=200,
        )
        return FOLLOWUP_PROMPT | llm

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            temperature=0.3,
            max_tokens=200,
        )
        return FOLLOWUP_PROMPT | llm

    if provider == "huggingface":
        from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint
        from langchain_core.messages import SystemMessage, HumanMessage
        from app.rubrics.prompts import FOLLOWUP_SYSTEM_PROMPT, FOLLOWUP_HUMAN_TEMPLATE

        endpoint = HuggingFaceEndpoint(
            repo_id=settings.HUGGINGFACE_MODEL,
            huggingfacehub_api_token=settings.HUGGINGFACE_API_TOKEN,
            max_new_tokens=200,
            temperature=0.3,
            task="text-generation",
        )
        llm = ChatHuggingFace(llm=endpoint)

        class HFFollowupWrapper:
            def invoke(self, vars):
                msgs = [
                    SystemMessage(content=FOLLOWUP_SYSTEM_PROMPT),
                    HumanMessage(content=FOLLOWUP_HUMAN_TEMPLATE.format(**vars)),
                ]
                resp = llm.invoke(msgs)
                return resp.content.strip().strip('"').strip("'")

        return HFFollowupWrapper()

    raise ValueError(f"Unknown ACTIVE_MODEL='{provider}'")


def generate_dynamic_followup(
    question_prompt: str,
    expected_points: List[str],
    candidate_answer: str,
    matched_points: List[str],
    missed_points: List[str],
    red_flags: List[str],
) -> str:
    """
    Generate a context-aware follow-up question based on the candidate's
    actual answer and what they missed.

    Returns the follow-up question as a plain string.
    """
    chain = _get_followup_llm()

    result = chain.invoke({
        "question_prompt": question_prompt,
        "expected_points": "\n".join(f"- {p}" for p in expected_points),
        "candidate_answer": candidate_answer,
        "matched_points": "\n".join(f"- {p}" for p in matched_points) if matched_points else "None",
        "missed_points": "\n".join(f"- {p}" for p in missed_points) if missed_points else "None",
        "red_flags": "\n".join(f"- {r}" for r in red_flags) if red_flags else "None",
    })

    # For Claude/OpenAI, result is an AIMessage object
    if hasattr(result, 'content'):
        return result.content.strip().strip('"').strip("'")

    # For HuggingFace wrapper, result is already a string
    return str(result).strip().strip('"').strip("'")
```

---

## Step 6 — Update `app/services/answers_service.py`

Replace the entire file. The key change: when `score < threshold`, call `generate_dynamic_followup()` instead of returning a predefined YAML follow-up.

```python
"""
app/services/answers_service.py
────────────────────────────────
Service for scoring answers and deciding follow-ups.
Fully stateless: the client supplies the full question object.

Phase 3 change: follow-ups are now dynamically generated by the LLM
based on the candidate's actual answer and specific missed points,
instead of returning predefined strings from the YAML pack.
"""
from app.core.config import settings
from app.rubrics.judge import score_answer, generate_dynamic_followup
from app.schemas.answer import AnswerSubmission, ScoreResult


def evaluate_answer(submission: AnswerSubmission) -> ScoreResult:
    """
    Score the candidate's answer and decide whether to issue a follow-up.
    If a follow-up is needed, generate it dynamically based on what was missed.
    """
    q = submission.question

    # Step 1 — Score the answer with the judge LLM
    judge_output = score_answer(
        question_prompt=q.prompt,
        competency=q.competency,
        expected_points=q.expected_answer_points,
        red_flags=q.red_flags,
        candidate_answer=submission.candidate_answer,
    )

    score = judge_output.score
    score_pct = (score / 5.0) * 100

    # Step 2 — Decide if a follow-up is needed
    current_followup_idx = submission.followup_index
    needs_followup = False
    next_followup = None
    next_followup_index = None

    if score < settings.SCORE_THRESHOLD:
        # Calculate which follow-up number this would be
        next_idx = 0 if current_followup_idx is None else current_followup_idx + 1

        # Check if we still have follow-up budget remaining
        if next_idx < settings.MAX_FOLLOWUPS_PER_QUESTION:
            # Generate a dynamic follow-up based on the actual answer
            try:
                dynamic_followup = generate_dynamic_followup(
                    question_prompt=q.prompt,
                    expected_points=q.expected_answer_points,
                    candidate_answer=submission.candidate_answer,
                    matched_points=judge_output.matched_points,
                    missed_points=judge_output.missed_points,
                    red_flags=judge_output.red_flags_triggered,
                )

                if dynamic_followup and len(dynamic_followup.strip()) > 10:
                    needs_followup = True
                    next_followup = dynamic_followup
                    next_followup_index = next_idx

            except Exception:
                # If dynamic generation fails, don't block the response.
                # The interview continues without a follow-up for this question.
                pass

    return ScoreResult(
        score=score,
        score_percentage=round(score_pct, 1),
        rationale=judge_output.rationale,
        matched_points=judge_output.matched_points,
        missed_points=judge_output.missed_points,
        red_flags_triggered=judge_output.red_flags_triggered,
        needs_followup=needs_followup,
        next_followup=next_followup,
        next_followup_index=next_followup_index,
    )
```

---

## What does NOT change

These files are untouched:

- `app/main.py` — no new routes
- `app/api/v1/blueprint.py` — no API change
- `app/api/v1/questions.py` — no API change
- `app/api/v1/answers.py` — no API change (ScoreResult shape is the same)
- `app/schemas/answer.py` — no schema change (`next_followup` was already a string)
- `app/schemas/interview_plan.py` — no change
- `app/schemas/blueprint_request.py` — no change
- `app/models/prompts.py` — no change (blueprint prompt stays the same)
- `app/models/claude_model.py` — no change
- `app/models/openai_model.py` — no change
- `app/models/huggingface_model.py` — no change
- `app/models/factory.py` — no change
- `app/models/base.py` — no change
- `app/core/config.py` — no change
- `app/utils/resume_parser.py` — no change
- All YAML packs — no change (followups field stays for reference; just unused at runtime now)
- `requirements.txt` — no new dependencies

---

## How to verify after applying changes

### Test 1 — AI role matching

Start the server and test with a vague job title:

```
POST /api/v1/blueprint/generate
```

Form data:
```
resume       = Upload Aryan_june_CV.pdf (has LangChain, RAG, PyTorch, FastAPI)
job_title    = developer
target_level = senior
expectations = Knows AI stuff
must_haves   = ["coding skills"]
competencies = [{"id":"technical_depth","weight":0.5},{"id":"communication","weight":0.5}]
```

**Expected behavior:**
- Keyword matching tries `"developer"` → finds it in `ROLE_ALIASES` → returns `"software_engineer"`
- But wait — Aryan's resume is clearly AI/ML focused, not SWE

Now test with a title that has NO alias:

```
job_title = "AI guy"
```

- Keyword matching: `"ai_guy"` → not in aliases, not in SUPPORTED_ROLES, no substring or word match → fails
- AI classifier is called: sees "AI guy" + resume mentioning LangChain, RAG, PyTorch, LLM fine-tuning
- LLM returns `"ai_engineer"` → correct YAML loads ✅

Also test with:

```
job_title = "backend guy"
```

- Keyword matching: `"backend_guy"` → not in aliases, not in SUPPORTED_ROLES → fails
- But word overlap: `"backend"` overlaps nothing in SUPPORTED_ROLES → fails
- Wait — `"backend_guy"` IS in aliases as `"backend_engineer"` → No it's not... `"backend_guy"` is not in ROLE_ALIASES.
- AI classifier: sees "backend guy" + resume skills → decides "software_engineer" or "ai_engineer" depending on resume

### Test 2 — Dynamic follow-ups

```
POST /api/v1/answers/score
```

Send a weak answer:

```json
{
  "question": {
    "id": "q1",
    "competency": "technical_depth",
    "weight": 0.35,
    "difficulty": "advanced",
    "prompt": "You built a RAG pipeline over 20,000 PDFs. Walk me through your chunking strategy and how you ensured retrieval was reliable.",
    "expected_answer_points": [
      "Chunking strategy with reasoning",
      "Embedding model choice and why",
      "Retrieval evaluation approach",
      "Handling multi-doc queries"
    ],
    "red_flags": ["Just picked default chunk size", "No retrieval evaluation"],
    "followups": ["(ignored — dynamic generation is used instead)"]
  },
  "candidate_answer": "We used 512-token chunks because that is what the tutorial said. We used OpenAI embeddings. It worked fine.",
  "followup_index": null
}
```

**Expected behavior:**
- Judge scores ~1.5 (weak — no reasoning, no eval, red flag triggered)
- `1.5 < 3.5` → follow-up needed
- Dynamic follow-up generated based on actual answer, e.g.:
  - OLD (predefined): `"How would you handle a query needing info from 5 different documents?"`
  - NEW (dynamic): `"You mentioned using 512-token chunks from a tutorial — what would you look at to decide if that chunk size is actually right for your specific documents? And once chunks are indexed, how would you know the retrieval is returning relevant results?"`
- The dynamic follow-up directly references their answer ("512-token chunks from a tutorial") and steers toward their biggest gap (no evaluation strategy)

### Test 3 — Strong answer still skips follow-up

```json
{
  "question": { ... same as above ... },
  "candidate_answer": "We used semantic chunking based on paragraph boundaries with BGE embeddings. We built a 200-query test set and measured recall@5. Used cross-encoder reranking.",
  "followup_index": null
}
```

**Expected:** Score ~4.5 → `needs_followup: false` → no follow-up generated. Same as before.

---

## Important notes for Claude Code

1. `role_classifier.py` is a NEW file in `app/knowledge_base/`. Create it.
2. `loader.py` is fully REPLACED — the new version has aliases + AI fallback.
3. `answers_service.py` is fully REPLACED — uses dynamic follow-ups.
4. `rubrics/prompts.py` is APPENDED to — add `FOLLOWUP_PROMPT` and its templates at the bottom. Do NOT remove the existing `JUDGE_PROMPT`.
5. `rubrics/judge.py` is APPENDED to — add `_get_followup_llm()` and `generate_dynamic_followup()` at the bottom. Do NOT remove existing functions.
6. `blueprint_service.py` is REPLACED — only change is `load_pack(request.job_title, resume_text=resume_text)`.
7. `load_pack()` signature changes from `load_pack(role)` to `load_pack(role, resume_text=None)`. The `resume_text` parameter is optional with a default of `None` so it stays backward compatible.
8. No new dependencies. No schema changes. No new API endpoints.
9. The YAML followups field stays in the pack files — it is just not used by the answers API anymore. Do not remove it from the YAML files.
10. Run `uvicorn app.main:app --reload` and test with `/health` first, then the three test cases above.