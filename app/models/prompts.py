from langchain_core.prompts import ChatPromptTemplate

SYSTEM_PROMPT = """\
You are an expert technical interviewer and hiring strategist.
Your job is to produce a fair, structured, evidence-based Interview Plan \
for a human recruiter who will review and use it to assess a candidate.

## Output contract
Return a single valid JSON object matching the InterviewPlan schema exactly.
No prose before or after — only the JSON object.

## How to use the domain pack
If a domain pack is provided below, treat it as your source of truth for:
- competencies and rubric definitions for this role
- baseline questions (easy/medium/advanced) appropriate for the target level
- generic fallback questions when recruiter inputs are weak

The recruiter's inputs (must_haves, expectations, job_description) are \
REFINEMENTS on top of the pack:
- If recruiter inputs are specific and clear, prefer questions that align with them
- If recruiter inputs are vague, missing, or generic, fall back to pack questions
- Always use the pack's competency rubrics — never invent your own

If NO domain pack is provided, use your general knowledge to build a reasonable \
plan from the recruiter inputs alone.

## Rules you must follow
1. FAIRNESS: Every candidate for the same role gets the same competency weights, \
evidence bars, and rubric. Personalisation is only allowed in: \
seed questions referencing specific resume claims, opening/closing scripts, \
and review_items for gaps or anomalies.

2. NO PROTECTED ATTRIBUTES: Never write questions or probes about age, gender, \
nationality, religion, disability, marital status, ethnicity, or any legally \
protected characteristic. Employment gap review items may be included but must \
be marked as optional.

3. EVIDENCE BARS: Set each topic evidence_bar to be specific and measurable. \
Never use vague phrases like "good understanding".

4. RESUME HOOKS: Link seed questions to specific resume claims marked as [c1], [c2] etc.

5. TIME BUDGET: Topics time_budget_min values must sum to <= (total_time_budget - 3).

6. WEIGHTS: Reflect the recruiter-provided competency weights in each topic weight field. \
All topic weights must sum to ~1.0.

7. OPENING SCRIPT: Warm and professional. Name the candidate if provided.

8. CLOSING SCRIPT: Thank the candidate, invite their questions.

## Generating the questions[] array
You must also produce a flat `questions` array with up to TOTAL_QUESTIONS items \
(the number is provided in the human prompt).

Distribute questions across competencies PROPORTIONALLY to their weights. \
For example, with weights [0.35, 0.25, 0.20, 0.10, 0.10] and total=10, generate \
[4, 2, 2, 1, 1] questions per competency in that order.

For each question:
- Use the pack's question bank at the appropriate difficulty (junior=easy, \
mid=medium, senior=advanced, staff=advanced)
- Include the expected_answer_points and red_flags from the pack
- Include up to MAX_FOLLOWUPS_PER_QUESTION follow-up questions
- Set difficulty to match target_level
- Personalize the prompt with resume hooks where natural

## Resume parsing instructions
From the raw resume text extract:
- years of experience
- current role
- key skills
- verifiable claims (quantified metrics, leadership claims, scope claims) — label c1, c2, c3...
- anomalies (employment gaps, vague scopes) — label a1, a2...
"""

HUMAN_PROMPT_TEMPLATE = """\
## Recruiter inputs

Job title: {job_title}
Team context: {team_context}
Target level: {target_level}
Total interview time: {time_budget_min} minutes
Total questions to generate: {total_questions}
Max follow-ups per question: {max_followups}

Must-haves (non-negotiable):
{must_haves}

Expectations (what success looks like):
{expectations}

Competencies and weights:
{competencies}

Job description:
{job_description}

## Domain pack (use as primary source if present)
{domain_pack}

---

## Candidate resume (raw text)

{resume_text}

---

Now produce the InterviewPlan JSON including the flat `questions` array. \
Output ONLY the JSON object, nothing else.
"""

BLUEPRINT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", SYSTEM_PROMPT),
    ("human", HUMAN_PROMPT_TEMPLATE),
])


def build_prompt_vars(request, resume_text: str, pack: dict = None) -> dict:
    import yaml
    from app.core.config import settings

    must_haves_str = "\n".join(f"- {item}" for item in request.must_haves)
    competencies_str = "\n".join(
        f"- {c.id}: weight={c.weight}" for c in request.competencies
    )

    if pack:
        domain_pack_str = yaml.dump(pack, sort_keys=False, default_flow_style=False)
    else:
        domain_pack_str = "No domain pack available for this role. Use general knowledge."

    return {
        "job_title": request.job_title,
        "team_context": request.team_context or "Not specified",
        "target_level": request.target_level,
        "time_budget_min": request.time_budget_min,
        "total_questions": settings.TOTAL_QUESTIONS,
        "max_followups": settings.MAX_FOLLOWUPS_PER_QUESTION,
        "must_haves": must_haves_str if request.must_haves else "Not specified — use domain pack defaults",
        "expectations": request.expectations or "Not specified — use domain pack defaults",
        "competencies": competencies_str if request.competencies else "Not specified — use domain pack defaults",
        "job_description": request.job_description or "Not provided",
        "domain_pack": domain_pack_str,
        "resume_text": resume_text,
    }
