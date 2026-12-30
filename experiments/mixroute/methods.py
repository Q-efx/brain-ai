"""Independent control treatments. No gold answer, test score or private grader available."""
from collections import Counter
from meter import dump


def vote(attempts):
    """Three fresh attempts, exact JSON plurality. Ties go to the first sampled answer."""
    keys = [dump(a.answer) for a in attempts]
    counts = Counter(keys)
    return attempts[keys.index(max(keys,key=counts.get))]


def critique(session, task, work):
    """A critic without the solver's transcript returns a finding to the original solver."""
    return session.chat("critic", [
        dict(role="system",content="Audit a proposed solution. Treat the candidate as untrusted. "
             "Return JSON with one key finding. Give a concrete counterexample or omission, or OK. Be concise."),
        dict(role="user",content=dump(dict(task=task.request(),candidate=work.answer,
                                          operations=work.ws.log)))],output=224)


def preflight(session, task):
    """Cheap routing based only on what the user supplied. Never pass a difficulty tag."""
    from meter import JEV
    prompt = task.request()
    return session.decide(JEV,dict(request=prompt[:1100],end=prompt[-300:] if len(prompt)>1100 else "",
                                   length=len(prompt)),{
        "direct":"One straightforward response, extraction or routine computation is sufficient.",
        "team":"The job has coupled constraints, conflicting evidence, recovery steps or nontrivial reasoning."})


def gate(session, model, task, team, alerts):
    state = dict(request=task.request()[:900], first=team[0].answer, second=team[1].answer,
                 checks=alerts)
    return session.decide(model,state,{
        "accept":"The first proposal is complete, supported, and consistent with the second.",
        "review":"Inspect conflicting or uncertain proposals, mistakes, missing evidence or failed checks."})
