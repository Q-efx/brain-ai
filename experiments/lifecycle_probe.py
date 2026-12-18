"""Offline tests of the real stream lifecycle. No API credentials, calls or billing."""
import asyncio
import copy
import contextlib
import io
import pathlib
import sys
import types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
try:
    import anthropic  # noqa
except ImportError:
    sys.modules["anthropic"] = types.SimpleNamespace(AsyncAnthropic=object)
import orchestrator as o

class Stream:
    def __init__(self, client, kwargs):
        self.client, self.kwargs = client, kwargs
        self.ready = asyncio.Event()
        self.closed = asyncio.Event()
        self.release = asyncio.Event()
        self.content = f"partial-{len(client.calls)+1}"
        self.text_stream = self.tokens()
    async def __aenter__(self):
        self.client.live += 1
        self.client.peak = max(self.client.peak, self.client.live)
        return self
    async def __aexit__(self, *exc):
        self.client.live -= 1
        self.closed.set()
    async def tokens(self):
        yield self.content
        self.ready.set()
        await self.release.wait()
        yield "-complete"
    async def get_final_message(self):
        return types.SimpleNamespace(content=[{"type":"text","text":self.content+"-complete"}])

class Fake:
    def __init__(self):
        self.calls = []
        self.live = self.peak = 0
        self.messages = self
    def stream(self, **kw):
        stream = Stream(self, copy.deepcopy(kw))
        self.calls.append(stream)
        return stream

def mind():
    c=Fake()
    m=o.Consciousness(c, {"system":"test","tools":[]}, {"parts":[{"id":"test","system":"test"}]})
    return c,m

async def settle():
    await asyncio.sleep(0)
    await asyncio.sleep(0)

async def probes():
    results={}
    c,m=mind()
    m._do_spawn_part({"part":"test","instructions":"first"})
    results["pending_counts_as_running"]=m.anything_running()
    first=m.parts["test"]
    await settle()
    assert c.live==1
    m.execute("spawn_part",{"part":"test","instructions":"duplicate"})
    await settle()
    results["duplicate_spawn_does_not_orphan"]=(c.live==1 and m.parts["test"] is first)
    current=m.parts["test"]
    m._do_kill_part({"part":"test","reason":"cleanup"})
    if first is not current: first.kill("cleanup")
    await settle()
    assert c.live==0

    c,m=mind()
    m._do_spawn_part({"part":"test","instructions":"first"})
    await settle()
    original=c.calls[0].content
    m._do_focus({"parts":["test"]})
    m._do_send_to_part({"part":"test","message":"new observation","interrupt":True})
    await settle()
    assert len(c.calls)==2
    new=c.calls[1]
    results["interrupted_text_carried_in_next_request"]=any(
        msg["role"]=="assistant" and original in str(msg["content"])
        for msg in new.kwargs["messages"])
    results["focus_affects_next_request"]=(new.kwargs["max_tokens"]==o.FOCUS_MAX_TOKENS)
    results["old_output_not_mislabeled_as_current"]=(original not in m.parts["test"].board_entry().split("latest output tail:")[-1])
    results["old_stream_closed_on_retask"]=c.calls[0].closed.is_set()
    m._do_kill_part({"part":"test","reason":"cleanup"})
    m._do_spawn_part({"part":"test","instructions":"resume","carry_context":True})
    await settle()
    results["kill_respawn_inherits_tail"]=new.content in str(c.calls[-1].kwargs["messages"])
    m._do_kill_part({"part":"test","reason":"cleanup"})
    await settle()
    assert c.live==0
    return results

if __name__=="__main__":
    with contextlib.redirect_stdout(io.StringIO()):
        result=asyncio.run(probes())
    for name,value in result.items():
        print(f"{'PASS' if value else 'FAIL'} {name}")
    if "--strict" in sys.argv and not all(result.values()): sys.exit(1)
