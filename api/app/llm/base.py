from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol

from app.extraction.preprocess import PreparedDoc
from app.extraction.schema import ExtractedInvoice


class LLMError(RuntimeError):
    """Model call failed. `retryable` means trying again later may work."""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class LLMConfigError(LLMError):
    def __init__(self, message: str):
        super().__init__(message, retryable=False)
        self.model_missing = False


@dataclass(frozen=True)
class ShopContext:
    name: str
    legal_name: str | None
    gstin: str | None
    state_code: str
    state_name: str


class LLMProvider(Protocol):
    name: str

    def extract_invoice(self, doc: PreparedDoc, shop: ShopContext) -> ExtractedInvoice: ...

    def chat_stream(self, messages: list[dict[str, Any]], system: str, tools: list[Any]) -> Iterator[Any]:
        """Phase 5: streaming chat with function calling."""
        ...
