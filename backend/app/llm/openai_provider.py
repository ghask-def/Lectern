import logging
import os
import time
from collections.abc import Iterator
from functools import cache

import openai
from openai.types.responses import Response
from pydantic import BaseModel

from app.llm.errors import LLMError

MAX_OUTPUT_TOKENS = 32000

logger = logging.getLogger(__name__)


@cache
def _client() -> openai.OpenAI:
    if not os.getenv("OPENAI_API_KEY"):
        raise LLMError("OPENAI_API_KEY isn't set in backend/.env.")
    return openai.OpenAI(max_retries=4)


def _request(method: str, **params) -> Response:
    started = time.perf_counter()
    try:
        response = getattr(_client().responses, method)(
            max_output_tokens=MAX_OUTPUT_TOKENS, **params
        )
    except openai.APIStatusError as error:
        raise LLMError(f"OpenAI request failed ({error.status_code}): {error.message}") from error
    except openai.APIConnectionError as error:
        raise LLMError("Couldn't reach the OpenAI API.") from error
    except openai.OpenAIError as error:
        raise LLMError(f"OpenAI request failed: {error}") from error

    _log_usage(params["model"], time.perf_counter() - started, response)

    if response.status == "incomplete":
        reason = response.incomplete_details.reason if response.incomplete_details else None
        if reason == "content_filter":
            raise LLMError("The model declined to plan this topic.")
        raise LLMError("The model's response was cut off before it finished.")

    for item in response.output:
        if item.type == "message" and any(part.type == "refusal" for part in item.content):
            raise LLMError("The model declined to plan this topic.")
    return response


def _log_usage(model: str, seconds: float, response: Response) -> None:
    usage = response.usage
    if usage is None:
        logger.info("%s took %.1fs", model, seconds)
        return
    details = usage.output_tokens_details
    reasoning = details.reasoning_tokens if details else 0
    logger.info(
        "%s took %.1fs: %d input tokens, %d output tokens (%d reasoning), %.0f output tokens/s",
        model,
        seconds,
        usage.input_tokens,
        usage.output_tokens,
        reasoning,
        usage.output_tokens / seconds if seconds else 0,
    )


def generate_text(model: str, *, system: str, prompt: str, effort: str) -> str:
    response = _request(
        "create",
        model=model,
        instructions=system,
        input=prompt,
        reasoning={"effort": effort},
    )
    text = response.output_text.strip()
    if not text:
        raise LLMError("The model returned an empty response.")
    return text


def generate_structured(
    model: str, schema: type[BaseModel], *, system: str, prompt: str, effort: str
) -> BaseModel:
    response = _request(
        "parse",
        model=model,
        instructions=system,
        input=prompt,
        reasoning={"effort": effort},
        text_format=schema,
    )
    if response.output_parsed is None:
        raise LLMError("The model's response didn't match the expected format.")
    return response.output_parsed


def stream_text(model: str, *, system: str, prompt: str, effort: str) -> Iterator[str]:
    started = time.perf_counter()
    try:
        with _client().responses.stream(
            model=model,
            instructions=system,
            input=prompt,
            reasoning={"effort": effort},
            max_output_tokens=MAX_OUTPUT_TOKENS,
        ) as stream:
            for event in stream:
                if event.type == "response.output_text.delta":
                    yield event.delta
            response = stream.get_final_response()
    except openai.APIStatusError as error:
        raise LLMError(f"OpenAI request failed ({error.status_code}): {error.message}") from error
    except openai.APIConnectionError as error:
        raise LLMError("Couldn't reach the OpenAI API.") from error
    except openai.OpenAIError as error:
        raise LLMError(f"OpenAI request failed: {error}") from error

    _log_usage(model, time.perf_counter() - started, response)
    if response.status == "incomplete":
        raise LLMError("The model's response was cut off before it finished.")
