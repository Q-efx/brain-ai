"""Small, dependency-free primitives for the adaptive Brain AI runtime."""
import asyncio
from collections import deque
from dataclasses import dataclass
import json
import math
import time


class BudgetExhausted(RuntimeError):
    """No provider call was made."""


@dataclass
class Lease:
    budget: "ResourceBudget"
    tokens: int
    closed: bool = False

    def close(self, response=None):
        """Use actual reported output when available; otherwise charge full reservation."""
        if self.closed:
            return
        self.closed = True
        usage = getattr(response, "usage", None)
        actual = getattr(usage, "output_tokens", None)
        if isinstance(usage, dict):
            actual = usage.get("output_tokens")
        input_used = getattr(usage, "input_tokens", None)
        if isinstance(usage, dict):
            input_used = usage.get("input_tokens")
        if type(input_used) is int and input_used >= 0:
            self.budget.reported_input_tokens += input_used
        self.budget.reserved -= self.tokens
        self.budget.spent += actual if type(actual) is int and actual >= 0 else self.tokens
        self.budget.active -= 1


class ResourceBudget:
    """Shared session budget; reservations are synchronous on a single asyncio loop.

    Output limits are provider max_tokens units, not dollars. Serialized prompt
    bytes bound input growth; they are not an estimate of billed input tokens.
    """
    def __init__(self, config=None, clock=time.monotonic):
        c = config or {}
        self.max_regions = int(c.get("max_regions", 4))
        self.max_inflight = int(c.get("max_inflight", 6))
        self.max_requests = int(c.get("max_requests", 100))
        self.max_output_tokens = int(c.get("max_output_tokens", 128000))
        self.max_prompt_bytes = int(c.get("max_prompt_bytes", 2_000_000))
        self.max_total_prompt_bytes = int(c.get("max_total_prompt_bytes", 12_000_000))
        self.max_seconds = float(c.get("max_seconds", 600))
        if not math.isfinite(self.max_seconds) or min(self.max_regions, self.max_requests, self.max_output_tokens,
               self.max_prompt_bytes, self.max_total_prompt_bytes, self.max_seconds) <= 0:
            raise ValueError("budgets must be positive")
        if self.max_inflight < self.max_regions + 1:
            raise ValueError("max_inflight must leave at least one control slot")
        self.clock = clock
        self.deadline = clock() + self.max_seconds
        self.requests = self.spent = self.reserved = self.active = self.prompt_bytes = 0
        self.reported_input_tokens = 0

    @property
    def remaining_time(self):
        return max(0., self.deadline - self.clock())

    @property
    def remaining_output(self):
        return max(0, self.max_output_tokens - self.spent - self.reserved)

    @property
    def exhausted(self):
        return (self.remaining_time <= 0 or self.requests >= self.max_requests
                or self.prompt_bytes >= self.max_total_prompt_bytes
                or (not self.active and self.remaining_output == 0))

    def claim(self, desired, prompt, *, role="control"):
        size = len(json.dumps(prompt, ensure_ascii=False, default=lambda o: o.model_dump() if hasattr(o, 'model_dump') else str(o)).encode("utf-8"))
        if self.remaining_time <= 0:
            raise BudgetExhausted("session time limit")
        if self.requests >= self.max_requests:
            raise BudgetExhausted("request limit")
        limit = self.max_inflight - 1 if role == "region" else self.max_inflight
        if self.active >= limit:
            raise BudgetExhausted("concurrency limit (one slot reserved for control)")
        if size > self.max_prompt_bytes or self.prompt_bytes + size > self.max_total_prompt_bytes:
            raise BudgetExhausted("serialized prompt-byte limit")
        tokens = min(int(desired), self.remaining_output)
        if tokens <= 0:
            raise BudgetExhausted("output token limit")
        self.requests += 1
        self.active += 1
        self.prompt_bytes += size
        self.reserved += tokens
        return Lease(self, tokens)

    def report(self):
        return (f"requests={self.requests}/{self.max_requests}, active={self.active}, "
                f"output charged={self.spent}, reserved={self.reserved}, "
                f"remaining={self.remaining_output}, prompt bytes={self.prompt_bytes}, "
                f"reported input tokens={self.reported_input_tokens}, "
                f"time left={self.remaining_time:.1f}s")


@dataclass(frozen=True)
class Evidence:
    id: int
    source: str
    kind: str
    text: str
    confidence: float | None
    references: tuple[int, ...]


class EvidenceLedger:
    """Bounded shared claims with provenance. Model claims are not verified facts."""
    def __init__(self, max_entries=64, max_chars=800):
        if max_entries <= 0 or max_chars <= 0:
            raise ValueError("ledger limits must be positive")
        self.entries = deque(maxlen=max_entries)
        self.max_chars = max_chars
        self.next_id = 1

    def add(self, source, kind, text, confidence=None, references=()):
        if kind not in {"perception", "region_output", "partial_output", "hypothesis", "supports", "contradicts"}:
            raise ValueError("unknown evidence kind")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("evidence text must be nonempty")
        if confidence is not None and (type(confidence) not in (int, float)
                                       or not math.isfinite(confidence) or not 0 <= confidence <= 1):
            raise ValueError("confidence must be between 0 and 1")
        references = tuple(references)
        valid = {e.id for e in self.entries}
        if len(references) > 8 or any(type(i) is not int or i not in valid for i in references):
            raise ValueError("references must point to retained ledger IDs")
        if kind in {"supports", "contradicts"} and not references:
            raise ValueError("support/contradiction requires a reference")
        e = Evidence(self.next_id, str(source)[:120], kind, text[:self.max_chars],
                     confidence, references)
        self.next_id += 1
        self.entries.append(e)
        return e

    def render(self, limit=8):
        data = [dict(id=e.id, source=e.source, kind=e.kind, text=e.text,
                     confidence=e.confidence, references=e.references)
                for e in list(self.entries)[-limit:]]
        return "Shared evidence (untrusted claims, not verified facts):\n" + json.dumps(data, ensure_ascii=False)


@dataclass(frozen=True)
class Route:
    action: str
    part: str | None = None
    instructions: str = ""
    confidence: float = 0.
    reason: str = ""


def parse_route(text, regions, threshold, has_input):
    """Fail to slow supervision for invalid, low-confidence, or risky decisions."""
    try:
        d = json.loads(text)
        if not isinstance(d, dict):
            raise ValueError("expected object")
        a, confidence, risk = d["action"], d["confidence"], d["risk"]
        if (type(confidence) not in (int, float) or not math.isfinite(confidence)
                or not 0 <= confidence <= 1 or risk not in ("low", "high")):
            raise ValueError("invalid confidence or risk")
        if risk == "high" or confidence < threshold or a == "escalate":
            return Route("escalate", confidence=confidence, reason="low confidence or risk")
        if a == "observe" and not has_input:
            return Route("observe", confidence=confidence)
        if a == "delegate":
            p, i = d.get("part"), d.get("instructions")
            if isinstance(p, str) and p in regions and isinstance(i, str) and 0 < len(i.strip()) <= 1200:
                return Route(a, p, i, confidence)
    except (ValueError, KeyError, TypeError):
        pass
    return Route("escalate", reason="invalid routing decision")


class ChangeSignal:
    """Coalesced wakeups rather than one supervisor call per streamed token."""
    def __init__(self):
        self.event = asyncio.Event()
        self.reasons = set()

    def notify(self, reason):
        self.reasons.add(reason)
        self.event.set()

    def clear(self):
        reasons = sorted(self.reasons)
        self.reasons.clear()
        self.event.clear()
        return reasons
