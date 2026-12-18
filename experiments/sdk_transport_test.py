"""Optional actual Anthropic SDK transport check; HTTP requests intercepted locally."""
import asyncio
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
try:
    from anthropic import AsyncAnthropic
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx
except ImportError:
    AsyncAnthropic = None

if AsyncAnthropic:
    from orchestrator import Consciousness

def message(model, text):
    return {"id":"msg_test","type":"message","role":"assistant","model":model,
            "content":[{"type":"text","text":text}],"stop_reason":"end_turn","stop_sequence":None,
            "usage":{"input_tokens":10,"output_tokens":5}}

def sse(model):
    m=message(model,"")
    m.update(content=[],stop_reason=None)
    m["usage"]["output_tokens"]=0
    events=[
        {"type":"message_start","message":m},
        {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}},
        {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"region answer"}},
        {"type":"content_block_stop","index":0},
        {"type":"message_delta","delta":{"stop_reason":"end_turn","stop_sequence":None},"usage":{"output_tokens":5}},
        {"type":"message_stop"}]
    return "".join(f'event: {e["type"]}\ndata: {json.dumps(e)}\n\n' for e in events)

@unittest.skipUnless(AsyncAnthropic, "install anthropic to run SDK transport integration")
class Transport(unittest.IsolatedAsyncioTestCase):
    async def test_real_sdk_router_stream_and_slow(self):
        requests=[]
        remaining_routes=["delegate","escalate"]
        def handle(request):
            body=json.loads(request.content)
            requests.append(body)
            if body.get("stream"):
                return httpx.Response(200,headers={"content-type":"text/event-stream"},text=sse(body["model"]))
            if body["model"]=="claude-haiku-4-5":
                action=remaining_routes.pop(0)
                data=dict(action=action,part="alpha",instructions="read",confidence=.95,risk="low")
            else:
                data="slow answer"
            return httpx.Response(200,json=message(body["model"],json.dumps(data)))
        transport=httpx.MockTransport(handle)
        async with AsyncAnthropic(api_key="local-test-only",base_url="https://test.invalid",
                                  max_retries=0,http_client=httpx.AsyncClient(transport=transport)) as client:
            mind=Consciousness(client,{"system":"test","tools":[],"router":{"enabled":True}},
                               {"parts":[{"id":"alpha","system":"test"}]})
            try:
                await mind.tick([{"type":"text","text":"hello"}])
                await asyncio.wait_for(mind.parts["alpha"].task,2)
                self.assertEqual(mind.parts["alpha"].state,"idle")
                self.assertTrue(any(e.text=="region answer" for e in mind.ledger.entries))
                await mind.tick([{"type":"text","text":"complex"}])
                self.assertEqual(len(requests),4)
                self.assertTrue(requests[1]["stream"])
                self.assertEqual(requests[0]["max_tokens"],256)
                self.assertNotIn("fallbacks",requests[3])
                self.assertEqual(mind.budget.spent,20)
                self.assertEqual(mind.budget.active,0)
            finally: await mind.shutdown()

if __name__=="__main__":
    unittest.main(verbosity=2)
