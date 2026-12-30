"""Pure-Python adapter between decisions middleware and MixRoute Gemini Decisions."""

import json


MODEL = "gemini-decision-2"
QUESTION_TYPES = {"action": "choice", "progress": "score",
                  "loop": "noul", "conflict": "noul", "ready": "noul"}


def packet(openai_body):
    """Convert middleware.request_for(trace) to the Google Decisions request."""
    questions = openai_body["questions"]
    if not isinstance(questions, list):
        raise TypeError("questions must be a list")
    if len(questions) != len(QUESTION_TYPES):
        raise ValueError("expected the middleware's five questions")

    source = openai_body["input"]
    if (not isinstance(source, list) or len(source) != 1
            or not isinstance(source[0], dict)):
        raise ValueError("expected the middleware input block")
    content = source[0]["content"]
    if (not isinstance(content, list) or len(content) != 1
            or not isinstance(content[0], dict)
            or content[0].get("type") != "input_json"):
        raise ValueError("expected the middleware trace JSON block")
    trace = content[0]["data"]

    converted = {}
    for question in questions:
        name = question["name"]
        kind = question["type"]
        if name not in QUESTION_TYPES or name in converted:
            raise ValueError("unexpected or duplicate question name")
        expected_kind = "predicate" if QUESTION_TYPES[name] == "noul" else QUESTION_TYPES[name]
        if kind != expected_kind:
            raise ValueError("unexpected question type: " + str(name))
        instructions = question["instructions"]
        item = {"type": "noul" if kind == "predicate" else kind,
                "instructions": instructions}
        if kind == "choice":
            item["criteria"] = {
                choice["value"]: choice["description"]
                for choice in question["choices"]
            }
        elif kind == "score":
            item["criteria"] = [level["description"]
                                for level in question["levels"]]
        elif kind != "predicate":
            raise ValueError("unsupported question type: " + str(kind))
        converted[name] = item
    if set(converted) != set(QUESTION_TYPES):
        raise ValueError("missing middleware question")

    return {"model": MODEL, "input": json.dumps(trace, ensure_ascii=False),
            "questions": converted}


def _usage(payload):
    if "usage" not in payload:
        return None
    raw = payload["usage"]
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise TypeError("usage must be an object")

    names = ("total_input_tokens", "total_output_tokens", "total_tokens")
    for key in names:
        if key in raw and (type(raw[key]) is not int or raw[key] < 0):
            raise ValueError("invalid usage token count")
    if not any(key in raw for key in names):
        return None

    input_tokens = raw.get("total_input_tokens")
    output_tokens = raw.get("total_output_tokens")
    total_tokens = raw.get("total_tokens")
    if total_tokens is None and input_tokens is not None and output_tokens is not None:
        total_tokens = input_tokens + output_tokens
    return {"input_tokens": input_tokens, "output_tokens": output_tokens,
            "total_tokens": total_tokens}


def _contains_refusal(value):
    if isinstance(value, dict):
        if "refusal" in value or value.get("type") == "refusal":
            return True
        return any(_contains_refusal(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_refusal(item) for item in value)
    return False


def normalize(payload, *, choice_only=False):
    """Convert a Google Decisions response to the middleware's answer shape."""
    if not isinstance(payload, dict):
        raise TypeError("response must be an object")
    if "error" in payload:
        raise ValueError("MixRoute returned an error")

    result = {"usage": _usage(payload)}
    if "model" in payload:
        result["model"] = payload["model"]
    if _contains_refusal(payload):
        result["answers"] = [{"type": "refusal"}]
        return result

    answers = payload["answers"]
    if not isinstance(answers, dict):
        raise TypeError("answers must be an object")
    if set(answers) != ({"action"} if choice_only else set(QUESTION_TYPES)):
        raise ValueError("missing or unexpected answer names")
    normalized = []
    for name, answer in answers.items():
        if not isinstance(answer, dict):
            raise TypeError("answer must be an object")
        kind = answer["type"]
        if kind != QUESTION_TYPES[name]:
            raise ValueError("unexpected answer type: " + str(name))
        row = {"name": name, "type": kind}
        if kind == "noul":
            row["type"] = "predicate"
            row["probability"] = answer["noul"]
            row["confidence"] = answer["confidence"]
        elif kind == "choice":
            row["choice"] = answer["choice"]
            row["confidence"] = answer["confidence"]
            probabilities = answer["probabilities"]
            if not isinstance(probabilities, dict):
                raise TypeError("choice probabilities must be an object")
            row["probabilities"] = [
                {"value": key, "probability": value}
                for key, value in probabilities.items()
            ]
        elif kind == "score":
            row["score"] = answer["score"]
            row["confidence"] = answer["confidence"]
            probabilities = answer["probabilities"]
            if not isinstance(probabilities, dict):
                raise TypeError("score probabilities must be an object")
            row["probabilities"] = [
                {"value": int(key), "probability": value}
                for key, value in probabilities.items()
            ]
        else:
            raise ValueError("unexpected answer type: " + str(kind))
        normalized.append(row)
    result["answers"] = normalized
    return result
