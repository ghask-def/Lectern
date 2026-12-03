from collections.abc import Iterator
from typing import Literal, TypeVar

from pydantic import BaseModel

from app.llm import anthropic_provider, openai_provider
from app.llm.errors import LLMError

__all__ = ["Effort", "LLMError", "generate_structured", "generate_text", "stream_text"]

Effort = Literal["none", "low", "medium", "high"]
Schema = TypeVar("Schema", bound=BaseModel)

_PROVIDERS = {"anthropic": anthropic_provider, "openai": openai_provider}


def _resolve(model_spec: str):
    provider, _, model = model_spec.partition(":")
    if provider not in _PROVIDERS or not model:
        raise LLMError(
            f"Invalid model setting {model_spec!r}. "
            "Use 'anthropic:<model-id>' or 'openai:<model-id>'."
        )
    return _PROVIDERS[provider], model


def generate_text(model_spec: str, *, system: str, prompt: str, effort: Effort) -> str:
    provider, model = _resolve(model_spec)
    return provider.generate_text(model, system=system, prompt=prompt, effort=effort)


def generate_structured(
    model_spec: str,
    schema: type[Schema],
    *,
    system: str,
    prompt: str,
    effort: Effort,
) -> Schema:
    provider, model = _resolve(model_spec)
    return provider.generate_structured(
        model, schema, system=system, prompt=prompt, effort=effort
    )


def stream_text(model_spec: str, *, system: str, prompt: str, effort: Effort) -> Iterator[str]:
    provider, model = _resolve(model_spec)
    return provider.stream_text(model, system=system, prompt=prompt, effort=effort)
