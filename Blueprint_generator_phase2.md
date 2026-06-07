# Blueprint Generator — Phase 2 Upgrade Instructions for Claude Code

This builds on the existing Blueprint Generator project (see `CLAUDE.md` and `Blueprint_generator.md` in the repo). You are **extending** the existing codebase — do not delete anything that's already there unless this document explicitly tells you to replace it.

## What's being added

1. **Knowledge base** — YAML domain packs per job role, used to enrich the InterviewPlan so the system produces a great plan even when recruiter inputs are weak.
2. **Questions API** — flattens the plan into a deterministic list of questions + follow-ups.
3. **Answers API** — accepts a candidate's answer, scores it with LLM-as-judge, decides if a follow-up is needed.

## Design decisions (locked — don't deviate)

- **Stateless answers API**: client sends back the full question object each time. No session storage.
- **Proportional question distribution** by competency weight (total = `TOTAL_QUESTIONS` from config).
- **Level mapping**: `junior → easy`, `mid → medium`, `senior → advanced`. Same axis, not mixed.
- **Scoring scale**: 1.0–5.0 (matches existing rubric). Follow-up threshold: **score ≥ 3.5** skips the follow-up (3.5 / 5 = 70%).
- **Judge LLM**: same provider as the blueprint generator (controlled by `ACTIVE_MODEL`).
- **KB format**: YAML.
- **Questions generated up-front**: extend `InterviewPlan` with a `questions[]` array — generated as part of the blueprint, not lazily.

---

## Updated folder structure

New folders and files are marked with `← NEW`. Existing files marked `← EDIT`.

```
app/
├── main.py                              ← EDIT (register new routers)
├── api/v1/
│   ├── blueprint.py                     (existing, unchanged)
│   ├── questions.py                     ← NEW
│   └── answers.py                       ← NEW
├── core/
│   └── config.py                        ← EDIT (add new settings)
├── knowledge_base/                      ← NEW folder
│   ├── __init__.py
│   ├── loader.py
│   └── packs/
│       ├── software_engineer.yaml
│       ├── ai_engineer.yaml
│       ├── system_designer.yaml
│       └── machine_learning_engineer.yaml
├── questions/                           ← NEW folder
│   ├── __init__.py
│   ├── distributor.py
│   └── generator.py
├── rubrics/                             ← NEW folder
│   ├── __init__.py
│   ├── prompts.py
│   └── judge.py
├── models/
│   └── prompts.py                       ← EDIT (KB-aware blueprint prompt)
├── schemas/
│   ├── interview_plan.py                ← EDIT (add Question, ExpectedAnswer)
│   └── answer.py                        ← NEW
├── services/
│   ├── blueprint_service.py             ← EDIT (load KB before LLM call)
│   ├── questions_service.py             ← NEW
│   └── answers_service.py               ← NEW
└── utils/                               (existing, unchanged)
requirements.txt                         ← EDIT (add pyyaml)
```

---

## Step 1 — Add `pyyaml` to requirements.txt

Append this line to the existing `requirements.txt`:

```
pyyaml==6.0.2
```

---

## Step 2 — Update `app/core/config.py`

Replace the entire file with this version. It adds the new settings at the bottom; everything from the original is preserved.

```python
from typing import Literal, List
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

    # ── Knowledge base / interview generation settings ──────────────

    # Supported job roles (must match a YAML file in app/knowledge_base/packs/)
    SUPPORTED_ROLES: List[str] = [
        "software_engineer",
        "ai_engineer",
        "system_designer",
        "machine_learning_engineer",
    ]

    # Total questions per interview (distributed across competencies by weight)
    TOTAL_QUESTIONS: int = 10

    # Maximum follow-ups allowed per main question
    MAX_FOLLOWUPS_PER_QUESTION: int = 2

    # Score threshold (out of 5.0) above which we skip follow-ups
    # 3.5 / 5.0 = 70% — matches the "70% of expected response" rule
    SCORE_THRESHOLD: float = 3.5


settings = Settings()
```

---

## Step 3 — Create the knowledge base

### `app/knowledge_base/__init__.py`

```python
# knowledge_base
```

### `app/knowledge_base/loader.py`

```python
"""
Loads YAML domain packs from app/knowledge_base/packs/.
Caches results in memory so we don't re-read on every request.
"""
from pathlib import Path
from typing import Dict, Any, Optional
import yaml

from app.core.config import settings

_PACKS_DIR = Path(__file__).parent / "packs"
_cache: Dict[str, dict] = {}


def _normalize_role(role: str) -> str:
    """Convert 'Senior AI Engineer' → 'ai_engineer' for matching."""
    role = role.lower().strip()
    # Strip seniority prefixes
    for prefix in ("senior ", "staff ", "junior ", "mid ", "lead ", "principal "):
        if role.startswith(prefix):
            role = role[len(prefix):]
    return role.replace(" ", "_").replace("-", "_")


def load_pack(role: str) -> Optional[Dict[str, Any]]:
    """
    Try to load a domain pack for the given role.
    Returns the parsed YAML dict, or None if no matching pack exists.
    """
    normalized = _normalize_role(role)

    if normalized in _cache:
        return _cache[normalized]

    # Try exact match first
    candidates = [normalized]

    # Try fuzzy matches against SUPPORTED_ROLES
    for supported in settings.SUPPORTED_ROLES:
        if supported in normalized or normalized in supported:
            candidates.append(supported)

    for candidate in candidates:
        pack_path = _PACKS_DIR / f"{candidate}.yaml"
        if pack_path.exists():
            with open(pack_path, "r", encoding="utf-8") as f:
                pack = yaml.safe_load(f)
            _cache[normalized] = pack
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
        "staff": "advanced",  # staff uses advanced bank
    }
    difficulty = level_map.get(level.lower(), "medium")
    questions = pack.get("question_bank", {}).get(difficulty, [])
    return questions
```

### `app/knowledge_base/packs/software_engineer.yaml`

```yaml
role: software_engineer
display_name: "Software Engineer"
version: v1
description: "General-purpose backend / full-stack software engineering"

competencies:
  - id: technical_depth
    definition: "Knowledge of programming languages, frameworks, and core CS concepts"
    rubric:
      1: "Knows syntax only; cannot explain mechanism or tradeoffs"
      2: "Names tools but vague on when/why to use them"
      3: "Explains a working design with some tradeoff awareness"
      4: "Clear tradeoffs, identifies >=1 failure mode, uses concrete examples"
      5: "First-principles reasoning, anticipates edge cases unprompted, discusses cost/scale"

  - id: system_design
    definition: "Ability to design components and reason about system architecture"
    rubric:
      1: "Cannot decompose a problem; jumps to code"
      2: "Names components but no integration story"
      3: "Reasonable decomposition with some justification"
      4: "Clear component boundaries, data flow, and tradeoffs"
      5: "Considers scalability, failure modes, monitoring, and evolution from the start"

  - id: debugging_rigor
    definition: "Systematic approach to diagnosing problems"
    rubric:
      1: "Random guess-and-check"
      2: "Checks logs but no hypothesis"
      3: "Forms hypothesis, uses some signals to confirm"
      4: "Systematic hypothesis -> evidence loop, isolates with metrics, verifies fix"
      5: "Above plus prevention (alerts, tests, runbooks), finds true root cause"

  - id: ownership
    definition: "Drives features end-to-end, takes responsibility for outcomes"
    rubric:
      1: "Waits for assignments, no ownership signals"
      2: "Owns assigned tickets only"
      3: "Owns a feature, coordinates with one or two stakeholders"
      4: "Owns delivery including testing, rollout, monitoring"
      5: "Sets technical direction, mentors others, owns business outcome not just delivery"

  - id: communication
    definition: "Explains technical decisions clearly to varied audiences"
    rubric:
      1: "Jargon-heavy, no structure"
      2: "Can explain to engineers but not stakeholders"
      3: "Adapts to audience with prompting"
      4: "Clear, structured, adapts naturally to listener"
      5: "Persuasive, anticipates questions, can disagree constructively"

question_bank:
  easy:
    - id: q_basic_oop
      competency: technical_depth
      prompt: "What is the difference between an interface and an abstract class? Give a use case for each."
      expected_answer_points:
        - "Interface defines a contract, no state"
        - "Abstract class can have state and partial implementation"
        - "Use interface when you need multiple inheritance of behavior"
        - "Use abstract class when sharing code across related classes"
      red_flags: ["Says they're the same", "Cannot give a concrete use case"]
      followups:
        - "Why might a language prefer composition over inheritance entirely?"
        - "When would you use neither and just go with functions?"

    - id: q_basic_rest
      competency: system_design
      prompt: "Walk me through what happens when you submit a form on a web page."
      expected_answer_points:
        - "Browser sends HTTP POST request"
        - "Server processes and returns response"
        - "Status codes indicate success or error"
        - "Some mention of validation, headers, or session handling"
      red_flags: ["No mention of HTTP at all", "Confused about client vs server"]
      followups:
        - "How would you handle the form failing partway through submission?"

    - id: q_basic_debug
      competency: debugging_rigor
      prompt: "A user reports a button on your app isn't working. Walk me through how you'd investigate."
      expected_answer_points:
        - "Reproduce the bug first"
        - "Check browser console / network tab"
        - "Check server logs"
        - "Form a hypothesis before changing code"
      red_flags: ["Starts changing code immediately", "Asks them to clear cache without investigating"]
      followups:
        - "What if it only fails for some users?"

  medium:
    - id: q_db_indexing
      competency: technical_depth
      prompt: "You have a slow query on a 10M-row table. Walk me through how you'd diagnose and fix it."
      expected_answer_points:
        - "Use EXPLAIN to see the query plan"
        - "Identify if a full table scan is happening"
        - "Consider adding an index on filtered/joined columns"
        - "Mention tradeoff: indexes slow writes"
        - "Consider query rewriting before indexing"
      red_flags: ["Just says 'add an index'", "Doesn't mention EXPLAIN or query plan"]
      followups:
        - "What if adding the index makes other queries slower?"
        - "How would you measure the improvement?"

    - id: q_api_design
      competency: system_design
      prompt: "Design a REST API for a simple bookmark service: users can save URLs with tags and search them."
      expected_answer_points:
        - "Resource modeling: /bookmarks, /tags"
        - "HTTP verbs mapped correctly (POST create, GET read)"
        - "Auth mentioned (per-user isolation)"
        - "Search endpoint with query params"
        - "Pagination for list endpoints"
      red_flags: ["No mention of auth", "Uses GET to modify state"]
      followups:
        - "How would you handle bulk operations efficiently?"
        - "Where would you cache?"

    - id: q_concurrent_bug
      competency: debugging_rigor
      prompt: "Two users update the same record simultaneously and one update gets lost. How do you find and fix this?"
      expected_answer_points:
        - "Identifies it as a race condition"
        - "Suggests optimistic or pessimistic locking"
        - "Mentions version columns or timestamps"
        - "Discusses tradeoffs (lock contention vs retry overhead)"
      red_flags: ["Suggests 'just retry the write'", "Doesn't recognize the concurrency angle"]
      followups:
        - "How would you reproduce this reliably in a test?"

  advanced:
    - id: q_distributed_consistency
      competency: technical_depth
      prompt: "You're designing a system that needs both high availability and consistency. How do you think about the tradeoffs?"
      expected_answer_points:
        - "References CAP theorem accurately"
        - "Acknowledges you cannot have all three under partition"
        - "Names consistency models: strong, eventual, causal"
        - "Gives a concrete example of when to pick each"
        - "Discusses operational implications (read-after-write, monitoring)"
      red_flags: ["Says CAP means 'pick 2 of 3' without nuance", "Cannot name any consistency model"]
      followups:
        - "When would eventual consistency hurt your users in a way they'd notice?"
        - "How would you migrate from eventual to strong consistency on a live system?"

    - id: q_scaling_arch
      competency: system_design
      prompt: "Walk me through scaling a single-server web app to handle 10x more traffic."
      expected_answer_points:
        - "Identifies the bottleneck systematically (CPU, DB, network)"
        - "Vertical vs horizontal scaling tradeoffs"
        - "Caching layers (CDN, app cache, DB cache)"
        - "DB read replicas / sharding"
        - "Stateless app servers for horizontal scaling"
        - "Monitoring + load testing to verify"
      red_flags: ["Throws every tool at it without diagnosis", "Forgets the database"]
      followups:
        - "What would you measure to know you've actually solved the bottleneck?"
        - "Where would you draw the line on premature optimization?"

    - id: q_prod_outage
      competency: debugging_rigor
      prompt: "Tell me about the hardest production incident you've personally debugged. Walk me through how you found the root cause."
      expected_answer_points:
        - "Sets the scene (system, symptoms, blast radius)"
        - "Forms hypothesis based on signals (logs, metrics, traces)"
        - "Iterates: rejects hypotheses with evidence"
        - "Reaches a true root cause, not just a patch"
        - "Mentions prevention (alerts, tests, postmortem actions)"
      red_flags: ["Vague on the technical details", "Solution is unrelated to the root cause"]
      followups:
        - "What would you have monitored differently to catch it earlier?"

generic_fallback_questions:
  - prompt: "Tell me about a technical decision you made recently that you'd defend, even though some teammates disagreed."
    competency: ownership
  - prompt: "Walk me through a system you've worked on end-to-end. Where were the hard parts?"
    competency: technical_depth
  - prompt: "How do you explain a complex technical concept to a non-technical stakeholder? Give me an example."
    competency: communication
```

### `app/knowledge_base/packs/ai_engineer.yaml`

```yaml
role: ai_engineer
display_name: "AI Engineer"
version: v1
description: "LLM systems, RAG, agents, prompt engineering, model deployment"

competencies:
  - id: technical_depth
    definition: "Depth in LLMs, embeddings, retrieval, prompting, evaluation"
    rubric:
      1: "Treats LLMs as black boxes; cannot explain mechanism"
      2: "Knows API surface but not internals or failure modes"
      3: "Explains RAG / agents at component level with some tradeoff awareness"
      4: "Clear tradeoffs across embedding models, chunking, retrievers, rerankers"
      5: "Reasons from first principles about latency, cost, eval, drift, prompt brittleness"

  - id: system_design
    definition: "Designs production AI systems with eval, monitoring, fallback"
    rubric:
      1: "Wires API calls together, no consideration of failure"
      2: "Builds a working prototype but no eval or monitoring"
      3: "Includes basic eval and retry logic"
      4: "Designs eval harness, monitors drift, plans for graceful degradation"
      5: "Treats LLM as unreliable component; designs around it with caches, fallbacks, guardrails"

  - id: ownership
    definition: "Drives AI features end-to-end, owns the model's behavior in prod"
    rubric:
      1: "Builds a demo, hands off"
      2: "Owns prototype but not production"
      3: "Owns deployment and basic monitoring"
      4: "Owns eval, monitoring, iteration based on prod feedback"
      5: "Owns business outcome; iterates on prompts, retrieval, models based on real metrics"

  - id: debugging_rigor
    definition: "Diagnoses non-deterministic LLM failures systematically"
    rubric:
      1: "Re-runs and hopes; blames the model"
      2: "Tries prompt tweaks randomly"
      3: "Isolates: is it retrieval, prompt, or model?"
      4: "Uses traces, eval datasets, systematic prompt experiments"
      5: "Builds repro harness, A/B tests prompt changes, measures impact on real metrics"

  - id: communication
    definition: "Explains AI tradeoffs to non-AI stakeholders"
    rubric:
      1: "Hypes or hedges; no concrete claims"
      2: "Technical but inaccessible"
      3: "Adapts with prompting"
      4: "Sets realistic expectations, explains tradeoffs clearly"
      5: "Reframes problems for stakeholders; calibrates confidence honestly"

question_bank:
  easy:
    - id: q_prompt_basics
      competency: technical_depth
      prompt: "What makes a good prompt for an LLM? Give me an example of a bad prompt and how you'd improve it."
      expected_answer_points:
        - "Clear instructions, not ambiguous"
        - "Examples (few-shot) where appropriate"
        - "Explicit output format"
        - "Concrete bad-to-good example"
      red_flags: ["Cannot give a concrete example", "Thinks longer = better"]
      followups:
        - "How would you test if your prompt is robust?"

    - id: q_rag_basics
      competency: technical_depth
      prompt: "Explain what RAG is and why you'd use it instead of just calling an LLM directly."
      expected_answer_points:
        - "Retrieval + generation; injects relevant context"
        - "Solves: knowledge cutoff, hallucination, domain specificity"
        - "Mentions vector search / embeddings"
        - "Tradeoff vs fine-tuning (cost, freshness, control)"
      red_flags: ["Confuses RAG with fine-tuning", "Cannot explain when NOT to use RAG"]
      followups:
        - "When would RAG actually hurt your output quality?"

    - id: q_hallucination
      competency: ownership
      prompt: "How do you handle hallucinations in an LLM-powered feature you've built?"
      expected_answer_points:
        - "Defines hallucination concretely"
        - "Grounding via retrieval or citations"
        - "Validation / structured output"
        - "User-facing safeguards (confidence display, escape hatches)"
      red_flags: ["Says 'use a better model' without other measures", "No detection strategy"]
      followups:
        - "How do you measure hallucination rate in production?"

  medium:
    - id: q_rag_chunking
      competency: technical_depth
      prompt: "You're building a RAG system over 10,000 internal docs. Walk me through your chunking and retrieval strategy."
      expected_answer_points:
        - "Chunking strategy with reasoning (fixed size vs semantic)"
        - "Chunk overlap and why"
        - "Embedding model choice"
        - "Top-k retrieval + reranker"
        - "Evaluation strategy (retrieval recall, not just LLM output)"
      red_flags: ["Just picks default chunk size", "No mention of retrieval evaluation"]
      followups:
        - "How would you handle queries that need information from multiple docs?"
        - "What would you change if half your docs were tables and code?"

    - id: q_agent_design
      competency: system_design
      prompt: "Design an agent that helps engineers query their ML training pipeline in natural language. What tools, memory, and reasoning loop would you give it?"
      expected_answer_points:
        - "ReAct or similar reasoning loop"
        - "Tool list with clear schemas"
        - "Memory: short-term (conversation) + long-term (facts)"
        - "Error handling when tools fail"
        - "Guardrails on destructive actions"
      red_flags: ["No mention of error handling", "Gives the agent unbounded actions"]
      followups:
        - "How do you keep the agent from going in circles?"
        - "Where would you put a human in the loop?"

    - id: q_eval_design
      competency: debugging_rigor
      prompt: "Your LLM feature shipped last month. Quality has dropped this week. How do you find out why?"
      expected_answer_points:
        - "Check for drift in inputs (new query patterns)"
        - "Check for drift in retrieval results"
        - "Check for model / API changes (provider-side)"
        - "Use eval dataset to bisect"
        - "Sample real failures, categorize"
      red_flags: ["Just retunes the prompt", "No mention of eval dataset"]
      followups:
        - "How would you have caught this earlier?"

  advanced:
    - id: q_production_llm_arch
      competency: system_design
      prompt: "Design a production LLM service that handles 1000 QPS with strict latency SLAs and a tight budget. What's your architecture?"
      expected_answer_points:
        - "Caching layers (semantic cache, exact match)"
        - "Model routing: small model first, escalate to big model"
        - "Batching where possible"
        - "Streaming responses for perceived latency"
        - "Fallback when API errors or latency spikes"
        - "Cost monitoring per request"
      red_flags: ["No caching strategy", "Doesn't address cost"]
      followups:
        - "How would you measure semantic cache hit quality vs just hit rate?"
        - "Where's the biggest hidden cost in your design?"

    - id: q_eval_at_scale
      competency: technical_depth
      prompt: "How do you evaluate an LLM-powered product where there's no clear right answer? Walk me through your approach."
      expected_answer_points:
        - "Decomposes 'quality' into measurable dimensions"
        - "Uses LLM-as-judge with care (bias, eval drift)"
        - "Human review on sampled subset"
        - "Online metrics (user feedback, task completion)"
        - "Regression dataset that grows with bug reports"
      red_flags: ["Just relies on LLM-as-judge", "No human in the loop"]
      followups:
        - "How do you stop LLM-as-judge from preferring its own model's outputs?"

    - id: q_finetune_decision
      competency: ownership
      prompt: "When do you fine-tune vs prompt vs RAG? Tell me about a real decision you made."
      expected_answer_points:
        - "Clear framework: prompt first, RAG for knowledge, fine-tune for behavior/format/cost"
        - "Concrete real example with tradeoffs they weighed"
        - "Mentions data requirements for fine-tuning"
        - "Mentions ongoing maintenance cost"
      red_flags: ["Always picks one without context", "Vague on the example"]
      followups:
        - "What would have changed your decision?"

generic_fallback_questions:
  - prompt: "Tell me about the LLM system you're most proud of building. What was hard?"
    competency: technical_depth
  - prompt: "Walk me through a time an LLM in production failed in a way you didn't expect."
    competency: debugging_rigor
  - prompt: "How do you decide what 'good enough' looks like for an AI feature?"
    competency: ownership
```

### `app/knowledge_base/packs/system_designer.yaml`

```yaml
role: system_designer
display_name: "System Designer / Architect"
version: v1
description: "System architecture, scalability, distributed systems design"

competencies:
  - id: technical_depth
    definition: "Depth in distributed systems primitives and tradeoffs"
    rubric:
      1: "Knows buzzwords only"
      2: "Names patterns but no integration story"
      3: "Explains a working design with tradeoffs"
      4: "Reasons about consistency, partitioning, failure modes"
      5: "First-principles thinking on CAP, consensus, replication, sharding"

  - id: system_design
    definition: "End-to-end architecture design with constraints"
    rubric:
      1: "No structured approach"
      2: "Names components but no constraints-driven choices"
      3: "Reasonable decomposition with some justification"
      4: "Clear component boundaries, data flow, capacity estimates"
      5: "Drives from requirements -> SLOs -> architecture; iterates with constraints"

  - id: debugging_rigor
    definition: "Diagnoses architectural problems systematically"
    rubric:
      1: "No method"
      2: "Patches symptoms"
      3: "Forms hypothesis with some evidence"
      4: "Systematic isolation using metrics and traces"
      5: "Finds true root cause, addresses architectural issue, not just symptom"

  - id: ownership
    definition: "Drives architectural decisions and migrations"
    rubric:
      1: "Defers to others"
      2: "Owns small designs only"
      3: "Owns component-level designs"
      4: "Owns system-level designs and rollout"
      5: "Sets architectural direction across teams"

  - id: communication
    definition: "Communicates designs and tradeoffs across audiences"
    rubric:
      1: "Cannot articulate tradeoffs"
      2: "Technical but rambling"
      3: "Structured with prompting"
      4: "Clear, structured, adapts to audience"
      5: "Persuasive, leads design discussions, documents decisions"

question_bank:
  easy:
    - id: q_load_balancer
      competency: technical_depth
      prompt: "What does a load balancer do, and what algorithms can it use to distribute traffic?"
      expected_answer_points:
        - "Distributes traffic across servers"
        - "Round-robin, least connections, weighted, IP hash"
        - "Health checking"
        - "L4 vs L7 distinction"
      red_flags: ["Cannot name any algorithm", "Confuses with reverse proxy entirely"]
      followups:
        - "How would you handle a sticky session requirement?"

    - id: q_basic_caching
      competency: system_design
      prompt: "Where would you add caching in a typical web app, and why?"
      expected_answer_points:
        - "CDN for static assets"
        - "App-level cache (Redis/memcached) for hot data"
        - "DB query cache"
        - "Browser cache"
        - "Tradeoff: cache invalidation"
      red_flags: ["Just says 'add Redis everywhere'"]
      followups:
        - "How do you know when caching is making things worse?"

  medium:
    - id: q_message_queue
      competency: system_design
      prompt: "Design a notification system that delivers email, SMS, and push notifications to millions of users."
      expected_answer_points:
        - "Queue-based architecture (Kafka, SQS, RabbitMQ)"
        - "Separate workers per channel for isolation"
        - "Retry logic with backoff"
        - "Dead letter queues for failures"
        - "Rate limiting per channel/user"
        - "Idempotency"
      red_flags: ["No queue", "No retry strategy"]
      followups:
        - "What happens if the SMS provider is down for 2 hours?"
        - "How do you prevent duplicate notifications?"

    - id: q_db_sharding
      competency: technical_depth
      prompt: "Walk me through how you'd shard a user database. What's your sharding key and why?"
      expected_answer_points:
        - "Sharding by user_id (consistent hashing)"
        - "Tradeoff: query patterns that cross shards"
        - "Rebalancing strategy"
        - "Hot shard problem"
      red_flags: ["No consideration of cross-shard queries", "Picks created_at as shard key"]
      followups:
        - "What if you need to query all users in a region?"

  advanced:
    - id: q_distributed_lock
      competency: technical_depth
      prompt: "Design a distributed lock service for coordinating microservices. What are the failure modes?"
      expected_answer_points:
        - "Consensus mechanism (Raft, Paxos, or external like Redlock/Zookeeper)"
        - "Lock expiry / TTL"
        - "Network partition handling"
        - "Fencing tokens to prevent split-brain"
        - "Tradeoff: latency vs safety"
      red_flags: ["Suggests 'just use Redis SETNX' without addressing failure modes"]
      followups:
        - "What's the Redlock controversy and where do you stand?"

    - id: q_design_twitter
      competency: system_design
      prompt: "Design Twitter's timeline. Walk me through reads, writes, and how you handle celebrity users."
      expected_answer_points:
        - "Fan-out on write vs fan-out on read tradeoff"
        - "Hybrid: fan-out on write for normal users, fan-out on read for celebrities"
        - "Capacity estimates (reads/writes per second)"
        - "Caching strategy"
        - "Async processing"
        - "Database choice with reasoning"
      red_flags: ["No mention of celebrity fan-out problem", "No capacity estimates"]
      followups:
        - "How does your design change at 100x scale?"
        - "Where would your architecture break first?"

generic_fallback_questions:
  - prompt: "Walk me through the most complex system you've designed. What were the constraints?"
    competency: system_design
  - prompt: "Tell me about a design decision you'd make differently in hindsight."
    competency: ownership
```

### `app/knowledge_base/packs/machine_learning_engineer.yaml`

```yaml
role: machine_learning_engineer
display_name: "Machine Learning Engineer"
version: v1
description: "ML model development, training, deployment, MLOps"

competencies:
  - id: technical_depth
    definition: "Depth in ML algorithms, training, evaluation, and theory"
    rubric:
      1: "Knows library APIs only"
      2: "Picks models by trial and error"
      3: "Explains model choice with some reasoning"
      4: "Clear tradeoffs across model families, evaluation metrics, training dynamics"
      5: "First-principles reasoning about bias-variance, regularization, optimization"

  - id: system_design
    definition: "Designs ML systems: data pipelines, training, serving"
    rubric:
      1: "Notebook-only thinking"
      2: "Wires components together; no monitoring"
      3: "Basic pipeline with eval"
      4: "Feature store, training pipeline, serving with monitoring"
      5: "End-to-end MLOps with drift detection, A/B, rollback, retraining triggers"

  - id: debugging_rigor
    definition: "Diagnoses model and data issues systematically"
    rubric:
      1: "Random hyperparameter tuning"
      2: "Tries things without diagnosis"
      3: "Examines metrics, forms hypothesis"
      4: "Uses learning curves, error analysis, data slicing"
      5: "Distinguishes data, model, eval, and deployment issues; finds true cause"

  - id: ownership
    definition: "Drives ML projects from problem framing to prod impact"
    rubric:
      1: "Trains models on assigned datasets only"
      2: "Owns model training but not deployment"
      3: "Owns deployment but not monitoring"
      4: "Owns full lifecycle including retraining"
      5: "Owns business metric; iterates model based on prod impact"

  - id: communication
    definition: "Communicates model behavior and tradeoffs"
    rubric:
      1: "Talks about metrics in isolation"
      2: "Cannot explain to non-ML audience"
      3: "Adapts with prompting"
      4: "Clear, calibrated, honest about model limitations"
      5: "Frames ML choices in business terms; manages expectations well"

question_bank:
  easy:
    - id: q_overfitting
      competency: technical_depth
      prompt: "What is overfitting and how do you detect and prevent it?"
      expected_answer_points:
        - "Model memorizes training data, fails on unseen"
        - "Detect via train/val gap"
        - "Prevent: more data, regularization, simpler model, dropout, early stopping"
      red_flags: ["Cannot define it", "Says 'just use a bigger model'"]
      followups:
        - "When would high train/val gap be acceptable?"

    - id: q_metrics
      competency: technical_depth
      prompt: "When would you use F1 score instead of accuracy?"
      expected_answer_points:
        - "Imbalanced classes"
        - "Accuracy misleading when one class dominates"
        - "F1 balances precision and recall"
        - "Gives example use case"
      red_flags: ["Cannot give a concrete example"]
      followups:
        - "When is F1 a bad choice?"

  medium:
    - id: q_train_test_leak
      competency: debugging_rigor
      prompt: "Your model gets 95% on validation but 60% in production. Walk me through how you'd diagnose this."
      expected_answer_points:
        - "Suspect data leakage in validation split"
        - "Check distribution drift between val and prod"
        - "Check feature availability at inference time"
        - "Check label definition consistency"
      red_flags: ["Suggests just retraining", "No mention of leakage"]
      followups:
        - "How would you prevent this in your next project?"

    - id: q_feature_pipeline
      competency: system_design
      prompt: "Design the data pipeline for a recommendation model that retrains daily."
      expected_answer_points:
        - "Data ingestion + validation"
        - "Feature computation (batch + online consistency)"
        - "Training trigger + experiment tracking"
        - "Eval gate before deployment"
        - "Monitoring for drift"
      red_flags: ["No mention of train-serve skew", "No eval gate"]
      followups:
        - "How do you handle the feature computed offline being unavailable online?"

  advanced:
    - id: q_a_b_test
      competency: ownership
      prompt: "You've trained a new model with better offline metrics. How do you ship it to production responsibly?"
      expected_answer_points:
        - "Shadow mode first (run alongside, compare)"
        - "A/B test with small percentage"
        - "Define business metric upfront, not just model metric"
        - "Statistical significance"
        - "Rollback plan if metrics drop"
        - "Monitor for distribution shift in cohorts"
      red_flags: ["Just deploys to 100%", "No business metric tied to it"]
      followups:
        - "What if A/B shows no significant difference?"

    - id: q_drift_detection
      competency: system_design
      prompt: "Design a drift detection system for a production ML model. What signals do you monitor and how do you act?"
      expected_answer_points:
        - "Input distribution drift (KS test, PSI)"
        - "Prediction distribution drift"
        - "Performance drift (when ground truth lags)"
        - "Alert thresholds with low false positive rate"
        - "Automated retraining trigger vs human review"
      red_flags: ["Monitors only accuracy", "No alerting strategy"]
      followups:
        - "How do you handle drift when ground truth arrives weeks later?"

generic_fallback_questions:
  - prompt: "Tell me about an ML project where the model worked great offline but failed in production."
    competency: debugging_rigor
  - prompt: "How do you decide when a problem actually needs ML vs simpler rules?"
    competency: technical_depth
```

---

## Step 4 — Update `app/models/prompts.py`

Replace the entire `SYSTEM_PROMPT` constant with this KB-aware version. The rest of the file (template, `build_prompt_vars`) stays the same except `build_prompt_vars` now accepts an optional `pack` argument.

```python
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
```

---

## Step 5 — Extend `app/schemas/interview_plan.py`

Add these two new classes to the existing file (before `InterviewPlan`), then add the `questions` field to `InterviewPlan`:

```python
# Add this class after ReviewItem, before ResumeClaim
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


# Then add this field to InterviewPlan (after review_items, before closing_script):
class InterviewPlan(BaseModel):
    role: str
    target_level: str
    time_budget_min: int
    opening_script: str
    resume_profile: ResumeProfile
    topics: List[Topic]
    review_items: List[ReviewItem]
    questions: List[Question] = Field(  # ← ADD THIS FIELD
        description="Flat list of all questions to ask, distributed by competency weight"
    )
    closing_script: str
    scoring_rubric_ref: str
```

---

## Step 6 — Create `app/schemas/answer.py`

```python
from typing import List, Optional
from pydantic import BaseModel, Field

from app.schemas.interview_plan import Question


class AnswerSubmission(BaseModel):
    """What the client sends when submitting a candidate's answer."""
    question: Question = Field(description="The full question object that was asked")
    candidate_answer: str = Field(description="The candidate's verbatim answer")
    followup_index: Optional[int] = Field(
        default=None,
        description="If this answer is for a follow-up, which one (0-indexed). None = main question."
    )


class ScoreResult(BaseModel):
    """What the API returns after scoring an answer."""
    score: float = Field(description="Score on 1.0–5.0 rubric scale")
    score_percentage: float = Field(description="Score as percentage (score / 5 * 100)")
    rationale: str = Field(description="Brief justification for the score")
    matched_points: List[str] = Field(description="Expected points the candidate covered")
    missed_points: List[str] = Field(description="Expected points the candidate missed")
    red_flags_triggered: List[str] = Field(description="Red flags found in the answer")
    needs_followup: bool = Field(description="True if score < threshold and follow-ups remain")
    next_followup: Optional[str] = Field(
        default=None,
        description="The next follow-up question to ask, or None if done"
    )
    next_followup_index: Optional[int] = Field(
        default=None,
        description="Index of next_followup in the question's followups list"
    )
```

---

## Step 7 — Update `app/services/blueprint_service.py`

Replace the entire file with this KB-aware version:

```python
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
```

---

## Step 8 — Update the model classes to accept `pack`

In all three model files (`claude_model.py`, `openai_model.py`, `huggingface_model.py`), update the `generate_plan` signature to accept a `pack` argument and pass it to `build_prompt_vars`.

Update `app/models/base.py`:

```python
from abc import ABC, abstractmethod
from typing import Optional
from app.schemas.interview_plan import InterviewPlan
from app.schemas.blueprint_request import BlueprintRequest


class BaseBlueprintModel(ABC):

    @abstractmethod
    def generate_plan(
        self,
        request: BlueprintRequest,
        resume_text: str,
        pack: Optional[dict] = None,
    ) -> InterviewPlan:
        ...
```

Update `app/models/claude_model.py`:

```python
from typing import Optional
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
            max_tokens=8192,  # increased — questions array adds length
        )
        structured_llm = base_llm.with_structured_output(
            InterviewPlan,
            method="json_schema",
        )
        self.chain = BLUEPRINT_PROMPT | structured_llm

    def generate_plan(
        self,
        request: BlueprintRequest,
        resume_text: str,
        pack: Optional[dict] = None,
    ) -> InterviewPlan:
        prompt_vars = build_prompt_vars(request, resume_text, pack)
        return self.chain.invoke(prompt_vars)
```

Update `app/models/openai_model.py` the same way — add `pack: Optional[dict] = None` to the signature, pass it through, bump `max_tokens` to 8192.

Update `app/models/huggingface_model.py` the same way — pass `pack` to `build_prompt_vars`, bump `max_new_tokens` to 8192.

---

## Step 9 — Create `app/questions/` folder

### `app/questions/__init__.py`
```python
# questions
```

### `app/questions/distributor.py`

```python
"""
Distributes a total question count across competencies proportionally to weight.
"""
from typing import List, Dict


def distribute_questions(
    competency_weights: Dict[str, float],
    total: int,
) -> Dict[str, int]:
    """
    Given {competency_id: weight} and total questions to distribute,
    return {competency_id: question_count} with counts summing to total.

    Uses largest-remainder method to handle rounding fairly.
    """
    if not competency_weights:
        return {}

    # Initial allocation by weight
    raw = {cid: w * total for cid, w in competency_weights.items()}
    floor = {cid: int(v) for cid, v in raw.items()}
    remainders = {cid: raw[cid] - floor[cid] for cid in raw}

    allocated = sum(floor.values())
    leftover = total - allocated

    # Give leftover seats to largest remainders
    sorted_by_remainder = sorted(remainders.items(), key=lambda x: -x[1])
    for cid, _ in sorted_by_remainder[:leftover]:
        floor[cid] += 1

    # Ensure every competency gets at least 1 question
    for cid in floor:
        if floor[cid] == 0 and total >= len(competency_weights):
            # Steal from largest
            largest = max(floor, key=floor.get)
            floor[largest] -= 1
            floor[cid] = 1

    return floor
```

### `app/questions/generator.py`

```python
"""
Optional helper if you need to (re)generate questions from an existing plan
without re-calling the blueprint LLM. Not used in the main flow today, but
useful for testing and future caching.
"""
from typing import List
from app.schemas.interview_plan import InterviewPlan, Question


def flatten_questions(plan: InterviewPlan) -> List[Question]:
    """Return the plan's questions list as-is. Hook for future filtering/sorting."""
    return plan.questions
```

---

## Step 10 — Create `app/rubrics/` folder

### `app/rubrics/__init__.py`
```python
# rubrics
```

### `app/rubrics/prompts.py`

```python
from langchain_core.prompts import ChatPromptTemplate

JUDGE_SYSTEM_PROMPT = """\
You are a rigorous, fair, evidence-based interview answer evaluator.

Your job: score a candidate's answer on a 1.0 to 5.0 rubric scale.

## Scoring rubric (universal, 1.0–5.0)
- 1.0: Answer is wrong, missing, or shows no understanding
- 2.0: Names concepts but cannot explain mechanism or tradeoffs
- 3.0: Working understanding; covers some expected points; missing key depth
- 4.0: Clear, accurate, covers most expected points with concrete examples
- 5.0: Comprehensive; covers all expected points; volunteers tradeoffs/edge cases unprompted

You may use 0.5 increments (e.g., 3.5).

## How to score
1. Compare the answer to the expected_answer_points
2. Count which points are covered (matched_points) and which are missed (missed_points)
3. Check for any red_flags in the answer
4. Assign a score based on coverage + quality of reasoning
5. Write a 1-2 sentence rationale citing specifics from the answer

## Critical rules
- Be specific in matched_points and missed_points — quote or paraphrase the answer
- Do NOT inflate scores for verbose but empty answers
- Do NOT penalize concise answers that cover the key points well
- If red flags appear, cap the score at 2.5 unless the rest of the answer is exceptional
- Output ONLY a valid JSON object matching the schema. No prose.
"""

JUDGE_HUMAN_TEMPLATE = """\
## Question asked
{question_prompt}

## Competency being assessed
{competency}

## Expected answer points
{expected_points}

## Red flags to watch for
{red_flags}

## Candidate's answer
{candidate_answer}

---

Score this answer. Return only the JSON object.
"""

JUDGE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", JUDGE_SYSTEM_PROMPT),
    ("human", JUDGE_HUMAN_TEMPLATE),
])
```

### `app/rubrics/judge.py`

```python
"""
LLM-as-judge: scores a candidate's answer against expected points.
Uses the same provider as the blueprint generator (ACTIVE_MODEL).
"""
from typing import List
from pydantic import BaseModel, Field

from app.core.config import settings
from app.rubrics.prompts import JUDGE_PROMPT


class JudgeOutput(BaseModel):
    """The structured output we force the judge LLM to return."""
    score: float = Field(description="Score on 1.0–5.0 rubric")
    rationale: str = Field(description="1-2 sentence justification")
    matched_points: List[str] = Field(description="Expected points covered by the answer")
    missed_points: List[str] = Field(description="Expected points not covered")
    red_flags_triggered: List[str] = Field(description="Red flags found in the answer")


def _get_judge_llm():
    """
    Build a judge LLM using the same provider as the blueprint generator.
    Returns a chain that produces a JudgeOutput.
    """
    provider = settings.ACTIVE_MODEL.lower()

    if provider == "claude":
        from langchain_anthropic import ChatAnthropic
        llm = ChatAnthropic(
            model=settings.CLAUDE_MODEL,
            api_key=settings.ANTHROPIC_API_KEY,
            temperature=0,
            max_tokens=1024,
        )
        return JUDGE_PROMPT | llm.with_structured_output(
            JudgeOutput, method="json_schema"
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            temperature=0,
            max_tokens=1024,
        )
        return JUDGE_PROMPT | llm.with_structured_output(
            JudgeOutput, method="json_schema"
        )

    if provider == "huggingface":
        # HF doesn't support structured output natively; fall back to manual parsing
        import json
        import re
        from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint
        from langchain_core.messages import SystemMessage, HumanMessage
        from app.rubrics.prompts import JUDGE_SYSTEM_PROMPT, JUDGE_HUMAN_TEMPLATE

        endpoint = HuggingFaceEndpoint(
            repo_id=settings.HUGGINGFACE_MODEL,
            huggingfacehub_api_token=settings.HUGGINGFACE_API_TOKEN,
            max_new_tokens=1024,
            temperature=0.1,
            task="text-generation",
        )
        llm = ChatHuggingFace(llm=endpoint)

        class HFJudgeWrapper:
            def invoke(self, vars):
                msgs = [
                    SystemMessage(content=JUDGE_SYSTEM_PROMPT),
                    HumanMessage(content=JUDGE_HUMAN_TEMPLATE.format(**vars) +
                                "\n\nReturn ONLY a JSON object. Start with { end with }."),
                ]
                resp = llm.invoke(msgs)
                # Extract JSON
                text = resp.content
                fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
                json_str = fenced.group(1) if fenced else text[text.find("{"):text.rfind("}")+1]
                return JudgeOutput.model_validate(json.loads(json_str))

        return HFJudgeWrapper()

    raise ValueError(f"Unknown ACTIVE_MODEL='{provider}'")


def score_answer(
    question_prompt: str,
    competency: str,
    expected_points: List[str],
    red_flags: List[str],
    candidate_answer: str,
) -> JudgeOutput:
    """Score one answer with the judge LLM."""
    chain = _get_judge_llm()
    return chain.invoke({
        "question_prompt": question_prompt,
        "competency": competency,
        "expected_points": "\n".join(f"- {p}" for p in expected_points),
        "red_flags": "\n".join(f"- {r}" for r in red_flags) if red_flags else "None specified",
        "candidate_answer": candidate_answer,
    })
```

---

## Step 11 — Create `app/services/questions_service.py`

```python
"""
Service for the questions endpoint: takes a full InterviewPlan
and returns the flat questions list (with metadata).
"""
from typing import List
from app.schemas.interview_plan import InterviewPlan, Question


def get_questions_from_plan(plan: InterviewPlan) -> List[Question]:
    """Return the questions array from a plan. Simple passthrough today."""
    return plan.questions


def get_question_by_id(plan: InterviewPlan, question_id: str) -> Question | None:
    """Find a specific question in the plan by its ID."""
    for q in plan.questions:
        if q.id == question_id:
            return q
    return None
```

---

## Step 12 — Create `app/services/answers_service.py`

```python
"""
Service for scoring answers and deciding follow-ups.
Fully stateless: the client supplies the full question object.
"""
from app.core.config import settings
from app.rubrics.judge import score_answer
from app.schemas.answer import AnswerSubmission, ScoreResult


def evaluate_answer(submission: AnswerSubmission) -> ScoreResult:
    """
    Score the candidate's answer and decide whether to issue a follow-up.
    """
    q = submission.question

    judge_output = score_answer(
        question_prompt=q.prompt,
        competency=q.competency,
        expected_points=q.expected_answer_points,
        red_flags=q.red_flags,
        candidate_answer=submission.candidate_answer,
    )

    score = judge_output.score
    score_pct = (score / 5.0) * 100

    # Decide if a follow-up is needed
    current_followup_idx = submission.followup_index
    needs_followup = False
    next_followup = None
    next_followup_index = None

    if score < settings.SCORE_THRESHOLD:
        # Score is weak — issue next follow-up if any remain
        next_idx = 0 if current_followup_idx is None else current_followup_idx + 1
        max_idx = min(len(q.followups), settings.MAX_FOLLOWUPS_PER_QUESTION) - 1

        if next_idx <= max_idx and next_idx < len(q.followups):
            needs_followup = True
            next_followup = q.followups[next_idx]
            next_followup_index = next_idx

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

## Step 13 — Create `app/api/v1/questions.py`

```python
"""
POST /api/v1/questions/from-plan
Body: { "plan": <full InterviewPlan JSON> }
Returns the flat questions array from the plan.

This is stateless — the client passes the plan they got from /blueprint/generate.
"""
from fastapi import APIRouter
from pydantic import BaseModel

from app.schemas.interview_plan import InterviewPlan, Question
from app.services.questions_service import get_questions_from_plan
from typing import List

router = APIRouter(prefix="/questions", tags=["Questions"])


class QuestionsRequest(BaseModel):
    plan: InterviewPlan


class QuestionsResponse(BaseModel):
    total: int
    questions: List[Question]


@router.post("/from-plan", response_model=QuestionsResponse)
def questions_from_plan(req: QuestionsRequest):
    questions = get_questions_from_plan(req.plan)
    return QuestionsResponse(total=len(questions), questions=questions)
```

---

## Step 14 — Create `app/api/v1/answers.py`

```python
"""
POST /api/v1/answers/score
Body: { "question": <Question JSON>, "candidate_answer": "<text>", "followup_index": null }

Returns: ScoreResult with score, rationale, and next_followup (if needed).
"""
from fastapi import APIRouter, HTTPException

from app.schemas.answer import AnswerSubmission, ScoreResult
from app.services.answers_service import evaluate_answer

router = APIRouter(prefix="/answers", tags=["Answers"])


@router.post("/score", response_model=ScoreResult)
def score_endpoint(submission: AnswerSubmission):
    try:
        return evaluate_answer(submission)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Scoring failed: {str(exc)}",
        )
```

---

## Step 15 — Update `app/main.py`

Add the two new routers. Replace the existing file with this:

```python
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
```

---

## After build — verify

Run:
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Then in Postman, test in this order:

### 1. Generate the plan (existing endpoint, now richer)
`POST http://localhost:8000/api/v1/blueprint/generate` — same form-data as before.
Response now includes a `questions: []` array with ~10 questions distributed by weight.

### 2. List questions
`POST http://localhost:8000/api/v1/questions/from-plan`
Body (raw JSON):
```json
{ "plan": <paste the full response from step 1 here> }
```

### 3. Score an answer
`POST http://localhost:8000/api/v1/answers/score`
Body (raw JSON):
```json
{
  "question": <paste one question object from step 2>,
  "candidate_answer": "Whatever the candidate said...",
  "followup_index": null
}
```

If `score < 3.5` and follow-ups exist, response will include `next_followup`. Call `/answers/score` again with that follow-up text and `followup_index: 0`.

---

## Important notes for Claude Code

1. This is an **upgrade**, not a fresh build. Do not delete existing files except where I explicitly say "replace the entire file with".
2. All four YAML packs must be created. Even short stubs are fine — but include at least the `competencies` and a few questions per difficulty level.
3. The `Optional[dict] = None` signature on `generate_plan` is critical — it's a backward-compatible change.
4. The `questions` field on `InterviewPlan` must be a new field, not a replacement for `topics`. Both stay.
5. Run `pip install -r requirements.txt` again after the edit to pick up `pyyaml`.
6. Confirm the `/health` endpoint shows the new settings before considering this done.