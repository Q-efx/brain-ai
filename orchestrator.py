"""
orchestrator.py — the runtime that emulates Consciousness.

    pip install anthropic pyyaml
    python orchestrator.py scenario_faculties.yaml     # or scenario_bicameral.yaml / scenario_lobes.yaml

How the emulation works
-----------------------
* Every brain part is an asyncio Task streaming from the Messages API.
  Its tokens land in a per-part buffer *as they arrive*, so Consciousness can
  judge a region on partial output, mid-thought.
* "Killing" a part = cancelling its asyncio task, which closes the HTTP stream
  and aborts generation server-side. Before the object is dropped we keep a
  carryover: the last N chars of its output and the last M images it was fed
  (configured per scenario under `defaults.carryover`).
* Respawning with carry_context=true seeds the new instance's first message
  with that carryover plus the kill reason, so it continues instead of
  cold-starting.
* Consciousness itself is a tool-calling loop on claude-fable-5. Each "tick"
  it receives (1) new perception drained from stdin and (2) a status board —
  the live tail of every part — and emits spawn/kill/send/focus tool calls,
  which this file executes.

Type stimuli at the prompt. `img:/path/to.png optional caption` sends an image.
`quit` exits.
"""

import asyncio
import base64
import json
import sys
from collections import deque
from pathlib import Path

import yaml
from anthropic import AsyncAnthropic

PART_MAX_TOKENS = 1024        # unfocused regions get short turns
FOCUS_MAX_TOKENS = 4096       # focused regions get room
CONSCIOUSNESS_MAX_TOKENS = 8000
STATUS_TAIL_CHARS = 400       # how much of each part's live output the board shows
MAX_TOOL_ROUNDS_PER_TICK = 8
TICK_SECONDS = 6              # re-tick cadence while parts are still working

MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".gif": "image/gif", ".webp": "image/webp"}


def tag(part_id: str, text: str) -> None:
    sys.stdout.write(f"\n\033[36m[{part_id}]\033[0m {text}")
    sys.stdout.flush()


def image_block(path: str) -> dict:
    p = Path(path)
    data = base64.standard_b64encode(p.read_bytes()).decode()
    return {"type": "image",
            "source": {"type": "base64",
                       "media_type": MEDIA.get(p.suffix.lower(), "image/png"),
                       "data": data}}


class BrainPart:
    """One region: its own conversation history, its own streaming task."""

    def __init__(self, client: AsyncAnthropic, part_id: str, spec: dict, defaults: dict):
        self.client = client
        self.id = part_id
        self.model = spec.get("model", defaults.get("model", "claude-opus-4-8"))
        self.effort = spec.get("effort", defaults.get("effort", "low"))
        self.system = spec["system"]
        self.modalities = spec.get("modalities", defaults.get("modalities", ["text"]))
        carry = defaults.get("carryover", {})
        self.tail_chars = carry.get("text_tail_chars", 1000)
        self.recent_images: deque = deque(maxlen=carry.get("last_images", 3))
        self.messages: list = []
        self.buffer = ""          # bounded carryover across turns
        self.turn_buffer = ""     # current turn only; board must not mix stimuli
        self.generation = 0
        self.instructions = ""    # current task, for the status board
        self.focused = False
        self.state = "idle"       # idle | thinking | dead
        self.task: asyncio.Task | None = None

    # -- input ---------------------------------------------------------------

    def stimulate(self, blocks: list) -> None:
        """Append a user turn and (re)start generation. Cancels an in-flight turn."""
        for b in blocks:
            if b.get("type") == "image":
                self.recent_images.append(b)
        if self.task and not self.task.done():
            self.task.cancel()
            if self.turn_buffer:
                self.messages.append({"role": "assistant", "content": [
                    {"type": "text", "text": self.turn_buffer + "\n[Generation interrupted by new stimulus]"}]})
        self.generation += 1
        self.turn_buffer = ""
        self.messages.append({"role": "user", "content": blocks})
        self.state = "thinking"  # mark it before asyncio runs the task
        self.task = asyncio.create_task(
            self._run_turn(self.generation, list(self.messages)), name=f"part:{self.id}")

    async def _run_turn(self, generation: int, messages: list) -> None:
        try:
            async with self.client.messages.stream(
                model=self.model,
                max_tokens=FOCUS_MAX_TOKENS if self.focused else PART_MAX_TOKENS,
                thinking={"type": "adaptive"},
                output_config={"effort": self.effort},
                system=self.system,
                messages=messages,
            ) as stream:
                async for text in stream.text_stream:
                    if generation != self.generation:
                        return
                    self.turn_buffer += text
                    self.buffer = (self.buffer + text)[-max(self.tail_chars, STATUS_TAIL_CHARS, 1):]
                    tag(self.id, text) if text.strip() else None
                final = await stream.get_final_message()
            # A canceled predecessor must not mutate the replacement's state.
            if generation != self.generation:
                return
            # keep thinking/text blocks intact for multi-turn continuity
            self.messages.append({"role": "assistant", "content": final.content})
            self.state = "idle"
        except asyncio.CancelledError:
            # killed (or re-stimulated) mid-generation; buffer keeps the partial output
            raise
        except Exception as e:  # noqa: BLE001 — a dying region shouldn't kill the mind
            if generation == self.generation:
                tag(self.id, f"<region error: {e}>")
                self.state = "idle"

    # -- death ---------------------------------------------------------------

    def kill(self, reason: str) -> dict:
        """Cancel generation; return the carryover the successor may inherit."""
        if self.task and not self.task.done():
            self.task.cancel()
        self.generation += 1
        self.state = "dead"
        return {"reason": reason,
                "tail": self.buffer[-self.tail_chars:],
                "images": list(self.recent_images)}

    def board_entry(self) -> str:
        tail = self.turn_buffer[-STATUS_TAIL_CHARS:].strip() or "(no output yet)"
        return (f"### {self.id}  [{self.state}{', FOCUSED' if self.focused else ''}]\n"
                f"task: {self.instructions or '(none)'}\n"
                f"latest output tail:\n{tail}")


class Consciousness:
    def __init__(self, client: AsyncAnthropic, config: dict, scenario: dict):
        self.client = client
        self.model = config.get("model", "claude-fable-5")
        self.effort = config.get("effort", "high")
        self.system = config["system"]
        self.tools = [{"name": t["name"], "description": t["description"],
                       "input_schema": t["input_schema"]} for t in config["tools"]]
        self.scenario = scenario
        self.defaults = scenario.get("defaults", {})
        self.part_specs = {p["id"]: p for p in scenario.get("parts", [])}
        self.parts: dict[str, BrainPart] = {}
        self.graveyard: dict[str, dict] = {}          # part_id -> last carryover
        self.recent_perception_images: deque = deque(maxlen=3)
        self.messages: list = []                      # its own continuous history

    # -- one tick --------------------------------------------------------------

    async def tick(self, perception_blocks: list) -> None:
        board = "\n\n".join(p.board_entry() for p in self.parts.values()) or "(no regions running)"
        content = list(perception_blocks)
        content.append({"type": "text",
                        "text": f"\n\nSTATUS BOARD\n{board}\n\n"
                                f"Regions available in this scenario: {list(self.part_specs)}"})
        self.messages.append({"role": "user", "content": content})

        for _ in range(MAX_TOOL_ROUNDS_PER_TICK):
            resp = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=CONSCIOUSNESS_MAX_TOKENS,
                betas=["server-side-fallback-2026-06-01"],
                fallbacks=[{"model": "claude-opus-4-8"}],   # rescue benign classifier refusals
                output_config={"effort": self.effort},
                system=[{"type": "text", "text": self.system,
                         "cache_control": {"type": "ephemeral"}}],
                tools=self.tools,
                messages=self.messages,
            )
            if resp.stop_reason == "refusal":
                tag("consciousness", "<request refused; skipping tick>")
                self.messages.pop()
                return

            self.messages.append({"role": "assistant", "content": resp.content})
            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            for b in resp.content:
                if b.type == "text" and b.text.strip():
                    tag("consciousness", b.text.strip())
            if not tool_uses:
                return

            results = []
            for tu in tool_uses:
                out = self.execute(tu.name, tu.input)
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": out})
            self.messages.append({"role": "user", "content": results})

    # -- the four verbs ----------------------------------------------------------

    def execute(self, name: str, args: dict) -> str:
        try:
            return getattr(self, f"_do_{name}")(args)
        except Exception as e:  # noqa: BLE001
            return f"error: {e}"

    def _do_spawn_part(self, args: dict) -> str:
        pid, instructions = args["part"], args["instructions"]
        if pid in self.parts:
            return f"{pid} is already running; use send_to_part or kill it first."
        spec = self.part_specs.get(pid) or {
            "id": pid,
            "system": f"You are the {pid.upper()} region of a simulated brain. "
                      f"Do only what this faculty does; respond in short increments."}
        part = BrainPart(self.client, pid, spec, self.defaults)
        part.instructions = instructions
        blocks: list = []
        if args.get("carry_context") and pid in self.graveyard:
            legacy = self.graveyard[pid]
            blocks.append({"type": "text", "text":
                           "You are a fresh instance of this region. Your predecessor was "
                           f"stopped because: {legacy['reason']}\n"
                           f"Its final output (continue from here, corrected):\n{legacy['tail']}"})
            blocks.extend(legacy["images"])
        blocks.append({"type": "text", "text": f"Your task from Consciousness: {instructions}"})
        self.parts[pid] = part
        part.stimulate(blocks)
        tag("orchestrator", f"spawned '{pid}'")
        return f"{pid} is running."

    def _do_kill_part(self, args: dict) -> str:
        pid = args["part"]
        part = self.parts.pop(pid, None)
        if part is None:
            return f"{pid} is not running."
        self.graveyard[pid] = part.kill(args["reason"])
        tag("orchestrator", f"killed '{pid}' ({args['reason']})")
        return f"{pid} stopped; its tail and recent images are retained for respawn."

    def _do_send_to_part(self, args: dict) -> str:
        part = self.parts.get(args["part"])
        if part is None:
            return f"{args['part']} is not running; spawn it first."
        blocks: list = [{"type": "text", "text": args["message"]}]
        if args.get("attach_recent_images") and "image" in part.modalities:
            blocks.extend(self.recent_perception_images)
        part.stimulate(blocks)
        return f"delivered to {args['part']}."

    def _do_focus(self, args: dict) -> str:
        focused = set(args["parts"])
        for pid, part in self.parts.items():
            part.focused = pid in focused
        return f"attention on {sorted(focused)}."

    def anything_running(self) -> bool:
        return any(p.state == "thinking" for p in self.parts.values())


# -- perception stream (stdin) ---------------------------------------------------

async def stdin_reader(queue: asyncio.Queue) -> None:
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line or line.strip() == "quit":
            await queue.put(None)
            return
        await queue.put(line.strip())


def line_to_blocks(line: str, mind: Consciousness) -> list:
    if line.startswith("img:"):
        rest = line[4:].split(maxsplit=1)
        img = image_block(rest[0])
        mind.recent_perception_images.append(img)
        blocks = [img]
        if len(rest) > 1:
            blocks.append({"type": "text", "text": f"PERCEPTION: {rest[1]}"})
        return blocks
    return [{"type": "text", "text": f"PERCEPTION: {line}"}]


async def main() -> None:
    scenario_path = sys.argv[1] if len(sys.argv) > 1 else "scenario_faculties.yaml"
    scenario = yaml.safe_load(Path(scenario_path).read_text())
    config = yaml.safe_load(Path(scenario.get("consciousness_ref", "consciousness.yaml")).read_text())

    client = AsyncAnthropic()
    mind = Consciousness(client, config, scenario)
    queue: asyncio.Queue = asyncio.Queue()
    asyncio.create_task(stdin_reader(queue))

    print(f"scenario: {scenario['scenario']} — regions: {list(mind.part_specs)}")
    print("type a stimulus (or img:/path.png caption). 'quit' exits.\n> ", end="", flush=True)

    while True:
        # wait for perception; while regions are busy, also re-tick periodically
        # so Consciousness can supervise partial output without new input.
        try:
            timeout = TICK_SECONDS if mind.anything_running() else None
            line = await asyncio.wait_for(queue.get(), timeout=timeout)
            if line is None:
                break
            blocks = line_to_blocks(line, mind)
        except asyncio.TimeoutError:
            blocks = [{"type": "text", "text": "(no new perception — supervision tick)"}]

        # drain anything else typed while we were waiting
        while not queue.empty():
            extra = queue.get_nowait()
            if extra is None:
                return
            blocks.extend(line_to_blocks(extra, mind))

        await mind.tick(blocks)
        print("\n> ", end="", flush=True)

    for pid in list(mind.parts):
        mind.parts[pid].kill("shutdown")


if __name__ == "__main__":
    asyncio.run(main())
