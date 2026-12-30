"""Duck.ai's chat models, their expected cost, and a tally of what was used today.

DuckDuckGo publishes a relative cost level per model, not a price or a message count:
https://duckduckgo.com/duckduckgo-help-pages/choosing-the-best-model-for-my-duckai-chat
"""
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

# Uses whichever model is selected in the Duck.ai tab, without changing it
SELECTED_MODEL = "duck-selected"
UNKNOWN_COST = "unknown"
# How many of today's requests are listed one by one
RECENT_REQUESTS = 100

# Fast is always used unless a request asks for more: "<model>:reasoning" or reasoning_effort.
DEFAULT_MODE = "fast"
MODES = ("fast", "reasoning", "extended")
_EFFORT_TO_MODE = {"none": "fast", "minimal": "fast", "low": "reasoning", "medium": "reasoning", "high": "extended"}
# Duck.ai's mode menu: "Reasoning is more thorough, but reaches usage limits 2-5x sooner."
_MODE_COST = {"reasoning": ", 2-5x for reasoning", "extended": ", 2-5x or more for extended reasoning"}


@dataclass(frozen=True)
class DuckModel:
    id: str       # Name API clients use
    page_id: str  # Name in Duck.ai's model picker: data-testid="model-picker-row-<page_id>"
    name: str
    cost: str     # Published cost level
    plan: str     # Lowest Duck.ai plan that includes it
    modes: Tuple[str, ...] = ()  # Extended needs Duck.ai Pro


CATALOG = [
    DuckModel("gpt-6-luna", "gpt-6-luna", "GPT-6 Luna", "extra low", "free", ("fast", "reasoning")),
    DuckModel("mistral-small-4", "mistral-small-2603", "Mistral Small 4", "extra low", "free"),
    DuckModel("gpt-oss-120b", "tinfoil/gpt-oss-120b", "gpt-oss-120b", "extra low", "free"),
    DuckModel("gemma-4-31b", "tinfoil/gemma4-31b", "Gemma 4 31B", "extra low", "free", ("fast", "reasoning")),
    DuckModel("gpt-5.4-mini", "gpt-5.4-mini", "GPT-5.4 mini", "low", "free", ("fast", "reasoning", "extended")),
    DuckModel("claude-haiku-5-5", "claude-haiku-5-5", "Claude Haiku 5.5", "medium", "free", ("fast", "reasoning")),
    DuckModel("gpt-6.1-terra", "gpt-6.1-terra", "GPT-6.1 Terra", "high", "plus", ("fast", "reasoning", "extended")),
    DuckModel("claude-sonnet-5-5", "claude-sonnet-5-5", "Claude Sonnet 5.5", "high", "plus", ("fast", "reasoning")),
    DuckModel("claude-opus-5-5", "claude-opus-5-5", "Claude Opus 5.5", "extra high", "pro", ("fast", "reasoning", "extended")),
    DuckModel("gpt-6.2-sol", "gpt-6.2-sol", "GPT-6.2 Sol", "extra high", "pro", ("fast", "reasoning", "extended")),
]

_BY_NAME = {name: m for m in CATALOG for name in (m.id, m.page_id)}


def find_model(name: Optional[str]) -> Optional[DuckModel]:
    """Look up a model by API or Duck.ai name, with or without the 'duck/' prefix."""
    return _BY_NAME.get((name or "").strip().removeprefix("duck/"))


def split_mode(name: str) -> Tuple[str, Optional[str]]:
    """Split "gpt-6-luna:reasoning" into the model name and the mode, if one is given."""
    base, separator, mode = name.strip().rpartition(":")
    return (base, mode) if separator else (mode, None)


def resolve_mode(suffix: Optional[str], reasoning_effort: Optional[str]) -> Optional[str]:
    """The mode to use, or None if the request names one that does not exist."""
    if suffix is not None:
        return suffix if suffix in MODES else None
    if reasoning_effort is not None:
        return _EFFORT_TO_MODE.get(reasoning_effort)
    return DEFAULT_MODE


def with_mode(name: str, mode: Optional[str]) -> str:
    return name if mode in (None, DEFAULT_MODE) else f"{name}:{mode}"


def expected_cost(cost: str, mode: Optional[str]) -> str:
    return cost + _MODE_COST.get(mode or DEFAULT_MODE, "")


class UsageTally:
    """Answers received since midnight UTC, when Duck.ai's daily limit resets.

    Kept in memory, so it starts again when the bridge restarts. It cannot see
    messages typed into Duck.ai directly.
    """

    def __init__(self) -> None:
        self._day = ""
        self._models: Dict[str, Dict[str, Any]] = {}
        self._recent: deque = deque(maxlen=RECENT_REQUESTS)

    def _roll_over(self) -> None:
        today = datetime.now(timezone.utc).date().isoformat()
        if today != self._day:
            self._day, self._models = today, {}
            self._recent.clear()

    def record(self, request_id: str, model: str, cost: str, prompt_tokens: int, completion_tokens: int) -> None:
        self._roll_over()
        entry = self._models.setdefault(
            model, {"expected_cost": cost, "requests": 0,
                    "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})
        entry["requests"] += 1
        entry["prompt_tokens"] += prompt_tokens
        entry["completion_tokens"] += completion_tokens
        entry["total_tokens"] += prompt_tokens + completion_tokens
        self._recent.append({
            "id": request_id,  # The same id as in the API response
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": model,
            "expected_cost": cost,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        })

    def snapshot(self) -> Dict[str, Any]:
        self._roll_over()
        by_cost: Dict[str, int] = {}
        for entry in self._models.values():
            by_cost[entry["expected_cost"]] = by_cost.get(entry["expected_cost"], 0) + entry["requests"]
        return {
            "day_utc": self._day,
            "requests": sum(by_cost.values()),
            **{key: sum(entry[key] for entry in self._models.values())
               for key in ("prompt_tokens", "completion_tokens", "total_tokens")},
            "requests_by_expected_cost": by_cost,
            "models": {name: dict(entry) for name, entry in self._models.items()},
            "recent": list(self._recent),
            "note": "Answers through this bridge since it started or since midnight UTC, whichever is later. "
                    "Tokens are estimates. Duck.ai does not publish its daily limit, so what is left is unknown.",
        }


usage_tally = UsageTally()
