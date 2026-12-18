"""Replay observed OpenAI router JSON against Brain AI's real parse_route.
No provider called; answer selection is an offline counterfactual, not a live pipeline.
Run from the repo root: python experiments/openai_benchmark/replay.py
"""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from fractions import Fraction
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from runtime_support import parse_route, ResourceBudget
data = json.loads((HERE / "observations.json").read_text())
solvers = data["solvers"]
regions = {"math", "code", "ops", "evidence", "planning"}
fast, mid, deep = solvers.values()

print("Direct solver results (manually graded normalized transcripts):")
for model, result in solvers.items():
    c = result["correct"]
    print(f"{model:16} {sum(c)}/{len(c)} accuracy={mean(c):.1%} mean_confidence={mean(result['confidence']):.1%}")

print("\nActual runtime route parsing and offline counterfactual answer selection:")
for name, rows in data["routers"].items():
    for threshold in (.85, .99, 1.0):
        actions = [parse_route(json.dumps(r), regions, threshold, True).action for r in rows]
        escalated = [i+1 for i, a in enumerate(actions) if a == "escalate"]
        for solver in (fast, mid):
            correct = sum((deep if action == "escalate" else solver)["correct"][i] for i, action in enumerate(actions))
            print(f"{name} threshold={threshold:.2f} escalations={escalated} delegated_solver={'Luna' if solver is fast else 'Sol'} score={correct}/12")
        if threshold == .85:
            assert {9, 10}.issubset(escalated)
            assert all(i not in escalated for i in [1,6,7,8,12])

print("\nIndependent deterministic checks of quantitative tasks:")
assert 240*(1-Fraction(15,100)) + 240*Fraction(15,100)*Fraction(2,3) == 228
# B-D-E is a critical path of length 10; this feasible schedule achieves it.
dur = dict(A=3,B=4,C=2,D=5,E=1)
start = dict(A=0,B=0,C=3,D=4,E=9)
end = {k:start[k]+dur[k] for k in dur}
for before, after in [('A','C'),('A','D'),('B','D'),('C','E'),('D','E')]:
    assert end[before] <= start[after]
for lane in [('A','C','E'),('B','D')]:
    assert all(end[a] <= start[b] for a,b in zip(lane,lane[1:]))
assert max(end.values()) == dur['B']+dur['D']+dur['E'] == 10
b = ResourceBudget({"max_output_tokens":1000})
r1,r2 = b.claim(400,{}),b.claim(400,{})
r1.close(SimpleNamespace(usage=SimpleNamespace(input_tokens=0,output_tokens=140)))
r2.close()
assert b.remaining_output == 460
r3 = b.claim(500,{})
assert r3.tokens == 460 # partial lease, not full 500
r3.close()
p = Fraction(2,100)*Fraction(9,10)**2
q = Fraction(98,100)*Fraction(1,10)**2
assert round(float(p/(p+q)),4) == .6231
assert max((8*p+7*q,p,q) for p in range(12) for q in range(9) if 3*p+q<=11 and p+2*q<=8) == (38,3,2)
assert int(250*.9 + 750*.2) == 375 and int(250*.1) == 25
print("6/6 deterministic checks passed (tasks 1,6,7,8,11,12).")
