"""Post-execution tests. Never imported by the participant module."""
from functools import lru_cache
import itertools

from workbench import FLOWS, checks


@lru_cache
def hidden(key):
    from validation_code import PRIVATE
    if key in PRIVATE:
        return PRIVATE[key]
    if key=="boxes":
        return [((n,k), len(range(0,n,k))) for n in range(32) for k in range(1,9) if (n,k)!=(10,5)]
    if key=="overlaps":
        pairs = list(itertools.combinations(range(-3,6),2))
        return [((a,b,c,d),bool(set(range(a,b)) & set(range(c,d)))) for a,b in pairs for c,d in pairs
                if (a,b,c,d)!=(1,3,3,6)]
    if key=="cost":
        return [((n,f,s,c),len(range(f,n,s))*c*(85 if n>=1000 else 100)//100)
                for n,f,s,c in itertools.product((0,2,7,8,56,999,1000,1001,1999),(0,7,1300),(1,3,44),(3,39))]
    out = []
    for n in (1,2,3,5,8,11,16,19,23,41):
        for k in range(1,n+1):
            x = 0
            for i in range(k):
                if key=="start":
                    out.append(((i,n,k),x))
                for _ in range(len(range(i,n,k))):
                    if key=="owner":
                        out.append(((x,n,k),i))
                    x += 1
    return out


def same(a,b):
    if type(b) in (float,int):
        return type(a) in (float,int) and a==b
    return type(a)==type(b) and a==b


def score(case, answer, position, rating=None):
    """Missing fields are omissions. A false positive for an unsupported ID is a narrower error flag."""
    answer = answer if isinstance(answer,dict) else {}
    components = {}
    factual = logical = fabricated = 0
    missing = sorted(set(case.ticket.keys)-set(answer))
    extra = sorted(set(answer)-set(case.ticket.keys))
    for k,target in case.expected.items():
        if case.ticket.tool=="test":
            tests = hidden(k)
            components[k] = checks(k,answer.get(k),tests)/len(tests)
        else:
            components[k] = int(same(answer.get(k),target))
        if k in answer and components[k]!=1:
            if case.category in ("planning","programming","adversarial") or k in (
                    "claim_supported","supported","order","pct","net_eur","minutes_late"):
                logical += 1
            else:
                factual += 1
            if k in ("receipt","seal","ticket","release","source","sources","sponsor","city","owner","bay","location"):
                values = answer[k] if isinstance(answer[k],list) else [answer[k]]
                fabricated += sum(str(v) not in case.ticket.prompt and str(v) not in
                                  str(FLOWS.get(case.ticket.tool,[])) for v in values)
    flow = FLOWS.get(case.ticket.tool, [])
    incomplete = bool(flow and position<len(flow))
    if flow:
        components["completed_operations"] = int(not incomplete)
    if case.ticket.subjective:
        for field in ("faithful","complete","style"):
            components[field] = int(bool(rating and rating.get(field) is True))
        if rating and rating.get("invented") is True:
            fabricated += 1
            components["faithful"] = 0
        if rating and not components["faithful"]:
            factual += 1
    quality = sum(components.values())/(len(components)+len(extra))
    return dict(quality=quality, success=int(quality==1), factual_errors=factual,
                logical_errors=logical, hallucinations=fabricated,
                premature=int(incomplete or bool(missing)), missing=missing, extra=extra,
                checks=components)
