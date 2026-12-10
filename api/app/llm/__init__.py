"""All LLM calls go through one provider interface; LLM_PROVIDER picks the implementation."""

from functools import lru_cache

from app.config import get_settings
from app.llm.base import LLMConfigError, LLMError, LLMProvider, ShopContext

__all__ = ["LLMConfigError", "LLMError", "LLMProvider", "ShopContext", "get_provider"]


@lru_cache
def get_provider() -> LLMProvider | None:
    """The configured provider, or None when AI is switched off / not configured."""
    s = get_settings()
    name = (s.llm_provider or "none").lower()
    if name == "gemini":
        if not (s.gemini_api_key and s.gemini_api_key.get_secret_value() and s.gemini_model):
            return None
        from app.llm.gemini import GeminiProvider

        return GeminiProvider(
            api_key=s.gemini_api_key.get_secret_value(),
            model=s.gemini_model,
            fallbacks=s.gemini_fallback_models,
            thinking_level=s.gemini_thinking_level,
            embed_model=s.gemini_embed_model,
        )
    if name == "none":
        return None
    raise LLMConfigError(f"Unknown LLM_PROVIDER '{name}'")
