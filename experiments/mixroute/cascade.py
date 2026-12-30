"""Evaluate a fixed routing rule with fresh traces. Controls share the same calls."""
import json
import os
from pathlib import Path
from routers import Local, Unavailable, predict

THRESHOLD = 0.8


def verified(case):
    receipt = case["receipt"]
    return (receipt is not None and receipt["verified"] is True
            and receipt["job"] == case["job"] and receipt["revision"] == case["revision"])


def select(first, second):
    if first.get("refused") or first.get("invalid"):
        return "hold", False
    if min(first["confidence"], first["choice_probability"]) < THRESHOLD:
        return second["guarded"], True
    return first["guarded"], False


def compare(run):
    cases = json.loads(Path(__file__).with_name("holdout.json").read_text(encoding="utf-8"))
    if len(cases) != 12 or len({c["id"] for c in cases}) != 12 or sum(map(verified, cases)) != 2:
        raise SystemExit("unexpected holdout")
    print("CONFIG", json.dumps(dict(variant="cascade", first="gemini-decision-2",
        second="gpt-6.2-sol", threshold=THRESHOLD, n=12, max_calls=20, retries=0,
        gate="verified receipt matching job and revision", controls="paired")))
    key = os.environ.get("MIXROUTE_API_KEY", "").strip()
    if not key:
        raise SystemExit("Missing MIXROUTE_API_KEY")
    run.step(1)
    run.phase("evaluate", total=12, unit="traces")
    rows = []
    for i, case in enumerate(cases, 1):
        row = dict(id=case["id"], pair=case["pair"], bypass=verified(case))
        if row["bypass"]:
            row.update(action="finish", gemini="finish", sol="finish", fallback=False)
        else:
            try:
                first = predict("gemini_choice", case["trace"], Local(), key)
                if first.get("refused") or first.get("invalid"):
                    raise Unavailable("first_unusable")
                second = predict("sol_json", case["trace"], Local(), key)
                if second.get("refused") or second.get("invalid"):
                    raise Unavailable("second_unusable")
            except Unavailable as exc:
                raise SystemExit(f"Stopped at case {i}: {exc}. No retry.") from None
            action, fallback = select(first, second)
            row.update(action=action, fallback=fallback, gemini=first["guarded"],
                       sol=second["guarded"], first=first, second=second)
        row["expected"] = case["expected"]
        rows.append(row)
        print("RESULT", json.dumps(row), flush=True)
        run.row("items", case=case["id"], category=row["expected"], action=row["action"],
                outcome="correct" if row["action"] == row["expected"] else "wrong")
        run.step(i, holdout_so_far=sum(r["action"] == r["expected"] for r in rows)/i)
    run.phase("score", total=1)
    used = [r for r in rows if not r["bypass"]]
    fallbacks = [r for r in used if r["fallback"]]
    metrics = dict(holdout_n=len(rows), actual_requests=2*len(used), fallbacks=len(fallbacks),
                   cascade_calls=len(used)+len(fallbacks), bypassed=len(rows)-len(used))
    for k in ("gemini", "sol", "action"):
        metrics[k+"_hits"] = sum(r[k] == r["expected"] for r in rows)
        metrics[k+"_false_finish"] = sum(r[k] == "finish" != r["expected"] for r in rows)
        metrics[k+"_missed_review"] = sum(r[k] != "review" == r["expected"] for r in rows)
        metrics[k+"_excess_review"] = sum(r[k] == "review" != r["expected"] for r in rows)
    if all("list_usd" in r[k] for r in used for k in ("first", "second")):
        fast = sum(r["first"]["list_usd"] for r in used)
        slow = sum(r["second"]["list_usd"] for r in used)
        metrics.update(gemini_usd=fast, sol_usd=slow, actual_list_usd=fast+slow,
                       cascade_usd=fast+sum(r["second"]["list_usd"] for r in fallbacks))
    print("SUMMARY", json.dumps(metrics, sort_keys=True), flush=True)
    run.step(1, **metrics)
