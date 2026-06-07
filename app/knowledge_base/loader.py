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
