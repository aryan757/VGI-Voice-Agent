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
