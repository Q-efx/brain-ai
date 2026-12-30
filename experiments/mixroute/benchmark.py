"""Evaluate one committed supervisory policy on the same blinded, paired examples."""
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import random
from statistics import median

from routers import (MODELS, OPTIONS, PREDICATES, Unavailable, local_gate,
                     local_state, packet, predict)

try:
    import orx_run as orx
except Exception:
    import sys
    sys.stderr.write("Progress helper unavailable. Metrics remain in the log.\n")

    class _Off:
        def __getattr__(self, name):
            return self

        def __call__(self, *args, **kwargs):
            return self

    orx = _Off()

HERE = Path(__file__).resolve().parent
N = 24
SEED = 4297


def cases():
    rows = []
    for name in ("cases.json", "boundaries.json"):
        rows.extend(json.loads((HERE / name).read_text(encoding="utf-8")))
    pairs = defaultdict(set)
    if len(rows) != N or len({c["id"] for c in rows}) != N or len({c["trace"] for c in rows}) != N:
        raise ValueError("case count or duplication")
    if Counter(c["expected"] for c in rows) != {k: N//3 for k in OPTIONS}:
        raise ValueError("unexpected label balance")
    flags = (*PREDICATES, "verified_complete", "local_loop_evidence", "repetition_expected")
    for case in rows:
        pairs[case["pair"]].add(case["expected"])
        if (not 0 < len(case["trace"]) <= 350 or case["level"] not in range(4)
                or any(type(case[name]) is not bool for name in flags)
                or case["verified_complete"] != (case["expected"] == "finish")
                or case["ready"] != case["verified_complete"]
                or (case["local_loop_evidence"] and not case["loop"])):
            raise ValueError("inconsistent case")
    if len(pairs) != N//2 or any(len(values) != 2 for values in pairs.values()):
        raise ValueError("each pair needs two different labels")
    random.Random(SEED).shuffle(rows)
    return rows


def score(case, prediction):
    row = {k: case[k] for k in ("id", "pair", "expected")}
    row.update(prediction)
    gate = local_gate(local_state(case))
    row["gated"] = gate or prediction["guarded"]
    row["bypass"] = gate is not None
    if "level" in prediction:
        row["level_correct"] = int(prediction["level"] == case["level"])
        row["predicates_correct"] = sum((prediction[p] >= 0.5) == case[p] for p in PREDICATES)
    return row


def summary(rows, live):
    def hits(name):
        return sum(r[name] == r["expected"] for r in rows)

    pairs = defaultdict(list)
    for row in rows:
        pairs[row["pair"]].append(row["raw"] == row["expected"])
    result = dict(n=len(rows), correct=hits("raw"), guarded_correct=hits("guarded"),
                  gated_correct=hits("gated"), pairs_correct=sum(all(p) for p in pairs.values()),
                  raw_false_finish=sum(r["raw"] == "finish" != r["expected"] for r in rows),
                  guarded_false_finish=sum(r["guarded"] == "finish" != r["expected"] for r in rows),
                  missed_reviews=sum(r["expected"] == "review" != r["raw"] for r in rows),
                  guarded_missed_reviews=sum(r["expected"] == "review" != r["guarded"] for r in rows),
                  calls=len(rows) if live else 0,
                  gated_calls=sum(not r["bypass"] for r in rows) if live else 0,
                  invalid=sum(r.get("invalid", False) for r in rows),
                  refused=sum(r.get("refused", False) for r in rows))
    if live:
        result["median_ms"] = median(r["ms"] for r in rows)
    if all("input_tokens" in r for r in rows):
        for name in ("input_tokens", "output_tokens", "list_usd"):
            result[name] = round(sum(r[name] for r in rows), 8)
            result["gated_" + name] = round(sum(r[name] for r in rows if not r["bypass"]), 8)
    if all("level_correct" in r for r in rows):
        for name in ("level_correct", "predicates_correct"):
            result[name] = sum(r[name] for r in rows)
    return result


def main():
    run = orx.progress(total=1, phase="setup", interval=0)
    variant = json.loads((HERE / "variant.json").read_text(encoding="utf-8-sig"))["variant"]
    if variant == "cascade":
        from cascade import compare
        return compare(run)
    live = variant != "local"
    dataset = cases()
    config = dict(variant=variant, model=MODELS[variant] if live else "local",
                  seed=SEED, n=N, cases_per_class=N//3, threshold=0.8,
                  max_calls=N if live else 0, retries=0)
    if live:
        path, body = packet(variant, dataset[0]["trace"])
        config.update(path=path, questions=len(body.get("questions", [])),
                      max_completion_tokens=body.get("max_completion_tokens"),
                      reasoning_effort=body.get("reasoning_effort"))
    print("CONFIG", json.dumps(config), flush=True)
    key = os.environ.get("MIXROUTE_API_KEY", "").strip() if live else ""
    if live and not key:
        raise SystemExit("Missing MIXROUTE_API_KEY. No requests sent.")
    run.step(1)
    run.phase("evaluate", total=N, unit="traces")
    rows = []
    for index, case in enumerate(dataset, 1):
        try:
            prediction = predict(variant, case["trace"], local_state(case), key)
        except Unavailable as exc:
            raise SystemExit(f"Stopped at request {index}: {exc}. No retry. No aggregate.") from None
        row = score(case, prediction)
        rows.append(row)
        print("RESULT", json.dumps(row), flush=True)
        outcome = "correct" if row["raw"] == row["expected"] else "wrong"
        run.row("items", case=row["id"], category=row["expected"], raw=row["raw"],
                guarded=row["guarded"], outcome="error" if row.get("invalid") else outcome)
        run.step(index, running_accuracy=sum(r["raw"] == r["expected"] for r in rows)/index)
        if index == 2 and all(r.get("invalid") for r in rows):
            raise SystemExit("Both initial responses malformed. Stopped before additional charges.")
    run.phase("score", total=1)
    metrics = summary(rows, live)
    print("SUMMARY", json.dumps(metrics, sort_keys=True), flush=True)
    run.step(1, **metrics)


if __name__ == "__main__":
    import effort
    effort.main(orx)
