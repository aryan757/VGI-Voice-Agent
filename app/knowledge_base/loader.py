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
