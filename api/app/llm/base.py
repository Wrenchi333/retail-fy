from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from app.extraction.preprocess import PreparedDoc
from app.extraction.schema import ExtractedInvoice


class LLMError(RuntimeError):
    """Model call failed. `retryable` means trying again later may work."""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.message = message  # always written by us for the user, never a raw error from a library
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


@dataclass(frozen=True)
class ToolSpec:
    """A function the model may call. `parameters` is a JSON-schema object."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class ChatTurn:
    role: Literal["user", "assistant"]
    text: str


@dataclass
class ChatEvent:
    type: Literal["text", "tool_call", "tool_result"]
    text: str = ""
    name: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    result: Any = None


# Runs one tool call for the signed-in shop and returns a JSON-able result.
ToolExecutor = Callable[[str, dict[str, Any]], Any]


class LLMProvider(Protocol):
    name: str

    def extract_invoice(self, doc: PreparedDoc, shop: ShopContext) -> ExtractedInvoice: ...

    def embed(self, texts: list[str], task: Literal["document", "query"]) -> list[list[float]]:
        """Unit-length vectors for the GST document search: 'document' for stored passages, 'query' for questions."""
        ...

    def chat_stream(
        self, history: list[ChatTurn], system: str, tools: list[ToolSpec], execute: ToolExecutor, max_rounds: int = 4
    ) -> Iterator[ChatEvent]:
        """Stream an answer. Tool calls run through `execute` (never inside the SDK) and are fed back."""
        ...
