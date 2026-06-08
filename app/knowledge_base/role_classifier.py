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
