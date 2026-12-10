import logging
import os
import time
from collections.abc import Iterator
from functools import cache

import anthropic
from anthropic.types import Message
from pydantic import BaseModel

from app.llm.errors import LLMError

MAX_TOKENS = 32000

logger = logging.getLogger(__name__)


@cache
def _client() -> anthropic.Anthropic:
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise LLMError("ANTHROPIC_API_KEY isn't set in backend/.env.")
    return anthropic.Anthropic(max_retries=4)


def _stream(model: str, system: str, prompt: str, effort: str, **extra) -> Message:
    started = time.perf_counter()
    try:
        with _client().messages.stream(
            model=model,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
            **extra,
        ) as stream:
            message = stream.get_final_message()
    except anthropic.APIStatusError as error:
        raise LLMError(f"Claude request failed ({error.status_code}): {error.message}") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("Couldn't reach the Claude API.") from error
    except anthropic.AnthropicError as error:
        raise LLMError(f"Claude request failed: {error}") from error

    seconds = time.perf_counter() - started
    logger.info(
        "%s took %.1fs: %d input tokens, %d output tokens (includes thinking), %.0f output tokens/s",
        model,
        seconds,
        message.usage.input_tokens,
        message.usage.output_tokens,
        message.usage.output_tokens / seconds if seconds else 0,
    )

    if message.stop_reason == "refusal":
        raise LLMError("Claude declined to plan this topic.")
    if message.stop_reason == "max_tokens":
        raise LLMError("Claude's response was cut off before it finished.")
    return message


def generate_text(model: str, *, system: str, prompt: str, effort: str) -> str:
    message = _stream(model, system, prompt, effort)
    text = "".join(block.text for block in message.content if block.type == "text").strip()
    if not text:
        raise LLMError("Claude returned an empty response.")
    return text


def generate_structured(
    model: str, schema: type[BaseModel], *, system: str, prompt: str, effort: str
) -> BaseModel:
    message = _stream(model, system, prompt, effort, output_format=schema)
    if message.parsed_output is None:
        raise LLMError("Claude's response didn't match the expected format.")
    return message.parsed_output


def stream_text(model: str, *, system: str, prompt: str, effort: str) -> Iterator[str]:
    started = time.perf_counter()
    try:
        with _client().messages.stream(
            model=model,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
        ) as stream:
            yield from stream.text_stream
            message = stream.get_final_message()
    except anthropic.APIStatusError as error:
        raise LLMError(f"Claude request failed ({error.status_code}): {error.message}") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("Couldn't reach the Claude API.") from error
    except anthropic.AnthropicError as error:
        raise LLMError(f"Claude request failed: {error}") from error

    seconds = time.perf_counter() - started
    logger.info("%s streamed in %.1fs: %d output tokens", model, seconds, message.usage.output_tokens)
    if message.stop_reason == "max_tokens":
        raise LLMError("Claude's response was cut off before it finished.")
