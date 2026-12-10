"""Google Gemini via the official google-genai SDK."""

import logging
import re
import time
from collections.abc import Iterator
from typing import Any, Literal

import numpy as np
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.extraction.preprocess import PreparedDoc
from app.extraction.schema import ExtractedInvoice
from app.llm.base import ChatEvent, ChatTurn, LLMConfigError, LLMError, ShopContext, ToolExecutor, ToolSpec

log = logging.getLogger(__name__)

EXTRACT_RULES = """You read Indian GST invoices, bills and receipts for a small retail shop and return JSON.

The shop using this app:
- Name: {name}{legal}
- GSTIN: {gstin}
- State: {state_name} (GST state code {state_code})

Rules:
- kind: "sale" if this shop is the seller; "purchase" if the shop is the buyer of goods it resells;
  "expense" for rent, electricity, phone/internet, transport, salaries, repairs and other running costs.
- party_name / party_gstin: the OTHER party (the customer for a sale, the supplier for a purchase/expense).
- Also fill seller_* and buyer_* exactly as printed.
- rate_before_gst is the per-unit price WITHOUT GST. If the bill only shows GST-inclusive prices or MRP,
  still give the inclusive price there and the printed line amount in `amount` — the app will check it.
- gst_percent is the total rate per line (CGST 9% + SGST 9% = 18). Use null if no GST is shown.
- supply_type: "inter" if IGST is charged, "intra" if CGST+SGST, null if no GST.
- printed_total: the final amount payable as printed. Numbers only — no commas, ₹ or "Rs".
- Dates are day-first in India (05/11/2026 = 2026-11-05). Return YYYY-MM-DD.
- Copy GSTINs exactly (15 characters). Never invent values: use null when unreadable.
- Item names may be in Hindi/Marathi or abbreviated; write a clear English name where you are sure.
- Skip lines that are totals, taxes, discounts summaries or round-off, but include discount lines only if
  they are separate priced items.
- Put anything unclear, handwritten or doubtful in notes."""


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        client: Any | None = None,
        retries: int = 2,
        fallbacks: list[str] | None = None,
        thinking_level: str | None = None,
        embed_model: str = "gemini-embedding-001",
    ):
        self.model = model
        self.models = [model, *[m for m in (fallbacks or []) if m != model]]
        self.retries = retries
        self.thinking_level = thinking_level or None
        self.embed_model = embed_model
        self._no_thinking: set[str] = set()
        self.last_model: str | None = None
        self.client = client or genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=90_000))

    # ---- invoice extraction -----------------------------------------------------------------------------------

    def _parts(self, doc: PreparedDoc) -> list[Any]:
        parts: list[Any] = []
        if doc.text:
            parts.append(types.Part.from_text(text=f"Invoice content (extracted text):\n```\n{doc.text}\n```"))
        for data, mime in doc.images:
            parts.append(types.Part.from_bytes(data=data, mime_type=mime))
        if doc.pdf:
            parts.append(types.Part.from_bytes(data=doc.pdf, mime_type="application/pdf"))
        parts.append(types.Part.from_text(text="Extract this invoice."))
        return parts

    def extract_invoice(self, doc: PreparedDoc, shop: ShopContext) -> ExtractedInvoice:
        system = EXTRACT_RULES.format(
            name=shop.name,
            legal=f" (legal name: {shop.legal_name})" if shop.legal_name else "",
            gstin=shop.gstin or "not registered / unknown",
            state_name=shop.state_name,
            state_code=shop.state_code,
        )
        parts = self._parts(doc)

        def call(model: str):
            config = types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=ExtractedInvoice,
                temperature=0,
                thinking_config=self._thinking(model),
            )
            return self.client.models.generate_content(model=model, contents=parts, config=config)

        return self.parse(self._call_models(call))

    def _thinking(self, model: str) -> types.ThinkingConfig | None:
        if not self.thinking_level or model in self._no_thinking:
            return None
        return types.ThinkingConfig(thinking_level=self.thinking_level)

    def _call_models(self, fn):
        """Try the main model, then each fallback, when a model is overloaded, over quota or missing."""
        last: LLMError | None = None
        for i, model in enumerate(self.models):
            has_fallback = i < len(self.models) - 1
            try:
                result = self._call(lambda: fn(model), model, fast_fail=has_fallback)
                self.last_model = model
                return result
            except LLMConfigError as e:
                if e.model_missing and has_fallback:
                    last = e
                    continue
                raise
            except LLMError as e:
                if not e.retryable:
                    raise
                log.warning("Gemini model %s unavailable (%s); %s", model, e, "trying the next one" if has_fallback else "giving up")
                last = e
        raise last or LLMError("The AI call failed.")

    @staticmethod
    def parse(response: Any) -> ExtractedInvoice:
        """Validate the model's JSON against the schema (never trust it blindly)."""
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, ExtractedInvoice):
            return parsed
        text = getattr(response, "text", None)
        if not text:
            raise LLMError("The AI returned an empty answer — try again or enter the bill by hand.")
        try:
            return ExtractedInvoice.model_validate_json(text)
        except ValidationError as e:
            log.warning("Gemini JSON failed validation: %s", e)
            raise LLMError("The AI's answer wasn't in the expected format — try again.") from e

    def _call(self, fn, model: str, fast_fail: bool = False):
        """One model with retries. With fast_fail, overload/quota errors return at once so a fallback can run."""
        delay = 2.0
        attempt = 0
        while True:
            try:
                return fn()
            except errors.ClientError as e:
                message = str(getattr(e, "message", "") or e).lower()
                if e.code in (401, 403):
                    raise LLMConfigError("The Gemini API key was rejected — check GEMINI_API_KEY.") from e
                if e.code == 404:
                    err = LLMConfigError(f"Gemini model '{model}' was not found — check GEMINI_MODEL.")
                    err.model_missing = True
                    raise err from e
                if e.code == 400 and "thinking" in message and model not in self._no_thinking:
                    self._no_thinking.add(model)  # this model doesn't support the configured thinking level
                    continue
                if e.code == 429:
                    quota = "quota" in message or "billing" in message
                    if not quota and not fast_fail and attempt < self.retries:
                        attempt += 1
                        time.sleep(delay)
                        delay *= 2
                        continue
                    if quota:
                        raise LLMError("The Gemini API key has run out of quota for this model. Check your plan, or try later.") from e
                    raise LLMError("The AI service is busy (rate limit). Try again in a minute.") from e
                raise LLMError(f"The AI couldn't read this file ({e.code}).", retryable=False) from e
            except errors.ServerError as e:
                if not fast_fail and attempt < self.retries:
                    attempt += 1
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise LLMError("The AI service is overloaded right now. Try again shortly.") from e
            except errors.APIError as e:
                raise LLMError("The AI service returned an error.") from e
            except Exception as e:  # network errors, timeouts
                if attempt < self.retries:
                    attempt += 1
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise LLMError("Couldn't reach the AI service. Check the internet connection.") from e

    # ---- embeddings (GST document search) ----------------------------------------------------------------------

    EMBED_DIMENSIONS = 768
    EMBED_BATCH = 100

    def embed(self, texts: list[str], task: Literal["document", "query"]) -> list[list[float]]:
        """Unit-length vectors (768 numbers). Gemini embeds stored passages and questions differently, hence `task`."""
        config = types.EmbedContentConfig(
            task_type="RETRIEVAL_DOCUMENT" if task == "document" else "RETRIEVAL_QUERY",
            output_dimensionality=self.EMBED_DIMENSIONS,
        )
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.EMBED_BATCH):
            result = self._embed_batch(texts[i : i + self.EMBED_BATCH], config, wait=task == "document")
            for e in result.embeddings:
                v = np.asarray(e.values, dtype=np.float32)
                vectors.append((v / (np.linalg.norm(v) or 1.0)).tolist())  # shortened vectors aren't unit length
        return vectors

    def _embed_batch(self, batch: list[str], config: Any, wait: bool) -> Any:
        """One embedding request. Loading documents (wait=True) waits out the free tier's per-minute limit, as the
        error suggests ("retry in 4s"); a chat question doesn't wait: its search falls back to keywords instead."""
        for attempt in range(4):
            try:
                return self.client.models.embed_content(model=self.embed_model, contents=batch, config=config)
            except errors.ClientError as e:
                message = str(getattr(e, "message", "") or e)
                if wait and e.code == 429 and "per minute" in message.lower() and attempt < 3:
                    hint = re.search(r"retry in ([\d.]+)s", message)
                    delay = min(65.0, float(hint.group(1)) + 1.0) if hint else 61.0
                    log.info("Embedding rate limit reached; retrying in %.0f s", delay)
                    time.sleep(delay)
                    continue
                raise self._classify(e, self.embed_model) from e
            except Exception as e:  # network errors, timeouts
                raise self._classify(e, self.embed_model) from e
        raise LLMError("The AI embedding service kept refusing requests. Try again in a few minutes.")

    # ---- chat with function calling -----------------------------------------------------------------------

    def chat_stream(
        self, history: list[ChatTurn], system: str, tools: list[ToolSpec], execute: ToolExecutor, max_rounds: int = 4
    ) -> Iterator[ChatEvent]:
        """Manual function-calling loop: stream -> run requested tools (scoped by `execute`) -> send results back.

        The SDK's automatic function calling is off, so no tool ever runs outside our executor.
        Model parts are sent back verbatim, which keeps Gemini's thought signatures intact.
        """
        contents = [
            types.Content(role="user" if t.role == "user" else "model", parts=[types.Part.from_text(text=t.text)])
            for t in history
            if t.text
        ]
        decls = [
            types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
            for t in tools
        ]
        for round_no in range(max_rounds + 1):
            use_tools = bool(decls) and round_no < max_rounds  # the last round must answer in text
            parts: list[Any] = []
            calls: list[Any] = []
            for chunk in self._stream(contents, system, decls if use_tools else None):
                for part in _parts_of(chunk):
                    parts.append(part)
                    if part.function_call:
                        calls.append(part.function_call)
                    elif part.text and not part.thought:
                        yield ChatEvent("text", text=part.text)
            if not calls:
                return
            contents.append(types.Content(role="model", parts=parts))
            replies = []
            for fc in calls:
                args = dict(fc.args or {})
                yield ChatEvent("tool_call", name=fc.name, args=args)
                try:
                    result = execute(fc.name, args)
                except Exception:  # a tool bug must not leak details or kill the answer
                    log.exception("Tool %s failed", fc.name)
                    result = {"error": "This lookup failed. Answer without it and say the data couldn't be fetched."}
                yield ChatEvent("tool_result", name=fc.name, args=args, result=result)
                replies.append(
                    types.Part(function_response=types.FunctionResponse(name=fc.name, id=fc.id, response={"result": result}))
                )
            contents.append(types.Content(role="user", parts=replies))

    def _stream(self, contents: list[Any], system: str, decls: list[Any] | None) -> Iterator[Any]:
        """Stream from the first model that accepts the request; fall back only before any output was sent."""
        last: LLMError | None = None
        for i, model in enumerate(self.models):
            has_fallback = i < len(self.models) - 1
            attempts = 0
            while True:
                config = types.GenerateContentConfig(
                    system_instruction=system,
                    tools=[types.Tool(function_declarations=decls)] if decls else None,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    temperature=0.4,
                    thinking_config=self._thinking(model),
                )
                started = False
                try:
                    for chunk in self.client.models.generate_content_stream(model=model, contents=contents, config=config):
                        started = True
                        self.last_model = model
                        yield chunk
                    return
                except Exception as e:
                    if started:
                        raise LLMError("The answer was cut off - please ask again.") from e
                    if (
                        isinstance(e, errors.ClientError)
                        and e.code == 400
                        and "thinking" in str(e).lower()
                        and model not in self._no_thinking
                    ):
                        self._no_thinking.add(model)
                        continue
                    err = self._classify(e, model)
                    if err.retryable and not getattr(err, "quota", False) and not has_fallback and attempts < 1:
                        attempts += 1
                        time.sleep(2)
                        continue
                    if (err.retryable or getattr(err, "model_missing", False)) and has_fallback:
                        log.warning("Gemini chat model %s unavailable (%s); trying the next one", model, err)
                        last = err
                        break
                    raise err from e
        raise last or LLMError("The AI service is unavailable.")

    @staticmethod
    def _classify(e: Exception, model: str) -> LLMError:
        if isinstance(e, errors.ClientError):
            message = str(getattr(e, "message", "") or e).lower()
            if e.code in (401, 403):
                return LLMConfigError("The Gemini API key was rejected - check GEMINI_API_KEY.")
            if e.code == 404:
                err = LLMConfigError(f"Gemini model '{model}' was not found - check GEMINI_MODEL.")
                err.model_missing = True
                return err
            if e.code == 429:
                if "quota" in message or "billing" in message:
                    err = LLMError("The Gemini API key has used up its quota for now. Try again later, or upgrade the key's plan.")
                    err.quota = True  # a fallback model may still work, but retrying this one won't
                    return err
                return LLMError("The AI service is busy (rate limit). Try again in a minute.")
            return LLMError(f"The AI couldn't answer that ({e.code}).", retryable=False)
        if isinstance(e, errors.ServerError):
            return LLMError("The AI service is overloaded right now. Try again shortly.")
        if isinstance(e, errors.APIError):
            return LLMError("The AI service returned an error.", retryable=False)
        return LLMError("Couldn't reach the AI service. Check the internet connection.")


def _parts_of(chunk: Any) -> list[Any]:
    cands = getattr(chunk, "candidates", None) or []
    if not cands or not cands[0].content or not cands[0].content.parts:
        return []
    return list(cands[0].content.parts)
