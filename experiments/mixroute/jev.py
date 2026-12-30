"""Jev System One over MixRoute. See https://docs.typesafe.ai/api/system-one.md."""
import math
import gemini

MODEL = "jev-1.16.0"


def packet(openai_body, choice_only=True):
    # Both providers accept the same choice criteria for this text-only rubric.
    shared = gemini.packet(openai_body)
    questions = shared["questions"]
    if choice_only:
        questions = {"action": questions["action"]}
    return dict(model=MODEL, state=shared["input"], questions=questions)


def normalize(payload, choice_only=True):
    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError("invalid envelope")
    usage = payload.get("usage")
    if usage is not None:
        usage = {k: usage.get(k) for k in ("input_tokens", "output_tokens")}
        if any(type(n) is not int or n < 0 for n in usage.values()):
            usage = None
        else:
            usage["total_tokens"] = sum(usage.values())
    if gemini._contains_refusal(payload):
        return {"usage": usage, "answers": [{"type": "refusal"}]}
    answers = payload["answers"]
    if set(answers) != ({"action"} if choice_only else set(gemini.QUESTION_TYPES)):
        raise ValueError("unexpected questions")
    rows = []
    for name, result in answers.items():
        kind = result["type"]
        if kind != gemini.QUESTION_TYPES[name]:
            raise ValueError("wrong answer type")
        if kind == "noul":
            # System One supplies the yes probability, without a separate confidence.
            rows.append(dict(name=name, type="predicate", probability=result["noul"]))
            continue
        probs = result["probabilities"]
        if not isinstance(probs, dict) or not probs or any(
                type(p) not in (int, float) or not math.isfinite(p) or not 0 <= p <= 1
                for p in probs.values()) or abs(sum(probs.values()) - 1) > .025:
            raise ValueError("invalid probabilities")
        parts = [{"value": int(k) if kind == "score" else k, "probability": p}
                 for k, p in probs.items()]
        rows.append({"name": name, "type": kind, kind: result[kind],
                     "confidence": result["confidence"], "probabilities": parts})
    # The shared parser validates confidence, choice consistency, levels and predicates.
    return {"usage": usage, "answers": rows}
