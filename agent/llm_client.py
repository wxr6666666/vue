from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class LLMResponse:
    content: str
    model: Optional[str] = None


class BaseLLMClient:
    """
    Optional extension point.
    Default implementation does not call any external LLM API.
    """

    def generate(self, prompt: str) -> LLMResponse:
        raise NotImplementedError("No LLM provider configured.")
