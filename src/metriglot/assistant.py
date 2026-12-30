"""Answers questions in the web app: the AI picks measures, Metriglot runs the queries.

Every service is reached through the Anthropic SDK, because DeepSeek and OpenCode offer the same
Messages API: https://api-docs.deepseek.com/guides/anthropic_api
OpenCode translates it for the models of others: https://opencode.ai/docs/console/api/inference
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

import anthropic
from pydantic import Field, ValidationError

from . import __version__
from .attachments import COMBINE, FILES, combine
from .catalog import Catalog
from .compiler import Query
from .engine import Engine
from .i18n import MetriglotError
from .reports import Content
from .results import shown, today
from .tools import INSTRUCTIONS, Tools, inline

DEEPSEEK_URL = "https://api.deepseek.com/anthropic"
DEEPSEEK_MODEL = "deepseek-flash"
OPENCODE_URL = "https://opencode.ai/inference"
CLAUDE_MODEL = "claude-opus-5-5"
DEEPSEEK_MODELS = ["deepseek-flash", "deepseek-v4-pro"]
OPENCODE_MODELS = [
    "deepseek-v4.1-flash",
    "deepseek-v4-pro",
    "glm-5.3",
    "qwen3.8-max",
    "kimi-k3.1-pro",
]
CLAUDE_MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
ROUNDS = 40
SECONDS = 900  # for one answer
READ_ROWS = 200  # by the AI: more would cost much and explain little
READ_CHARACTERS = 300_000  # of results within one answer, before the oldest are shortened
THOUGHT = 6000  # characters of a thought that people can read
STYLE = """\
Reply in the language of the user's latest question. Lead with the answer in one or two short
sentences, then add only what helps to understand it. Say which time range the numbers cover.
Write short paragraphs, or lines that start with "- ". Put the most important number in bold. Do not
write tables or headings. Show a query result instead: put its id in double brackets on a line of
its own, such as [[r2]], right after the sentence it supports. The page puts a chart or a table
there. A word after the id picks the view: [[r2 table]], [[r2 pivot]], [[r2 bar]], [[r2 line]],
[[r2 area]] or [[r2 pie]]. Pivot suits a result with two things to group by. Show one to three
results, only those the answer talks about, each once. For a single number, the text is enough.
Use the names of measures and fields, not their ids, and never mention result ids in the text.
If the question is about why something changed, compare groups step by step to find where it
comes from, and separate what the numbers show from what is only a guess. Before you write a guess,
look for measures that could prove it, also from other parts of the business such as staff, stock,
suppliers or money, and query them.
If the question names no period, use this year, say so, and look at how it went by month: a recent
change disappears in the total of a long period.
For a comparison use `compare` of query, and take the changes from its answer. In Chinese, a change
from the previous period is 环比, and only a change from the same period last year is 同比.
The first and last week or month of a result may be cut off by the time range. A low number there is
not a drop.
"""
REPORT = """\
Only when the user asks for a report, review or written analysis, write one with write_report
instead of answering at length. A question gets an answer, also one that takes many queries.
1. Query what it needs first. Usually: the main measures of the period with compare, how they went
   over time, the target if there is one, and what made the difference, by the fields that matter.
   Go one step deeper wherever a number stands out: which group, which product, since when, and
   which other measure moved with it. Six to fifteen queries are normal.
2. Every result has an id such as r3. Then call write_report once, with these ids for the figures.
   - title: subject and period. start and end: the days it is about.
   - summary: three to five lines that start with "- ", the most important one first, each with its
     key number in bold. Someone who reads only this knows what happened and what to do.
   - First section: the main measures as one figure with the view number.
   - Then one section for each finding, the most important one first. The title says the finding,
     not the topic: "Shenzhen lost four in ten visitors", not "Stores". The text explains in two to
     five sentences what it means and where it comes from, and does not read the figure out loud.
   - Last two sections: conclusions, then recommendations. Each recommendation says what to do, and
     which measure will show whether it worked.
   - Every number in the text comes from a result. Say so where something is only a guess.
3. Then reply with one or two sentences. The page opens the report, so do not repeat it, and do not
   show results in double brackets.
"""


class Written(Content):
    replaces_last: bool = Field(
        default=False,
        description="true: a new version of the last report of this conversation."
        " false: a report of its own",
    )


WRITE_REPORT = {
    "name": "write_report",
    "description": "Write a report with text and figures. Figures show results of your queries.",
    "input_schema": inline(Written.model_json_schema()),
}
LOOKUPS = ("describe_model", "search_model", "find_values")


@dataclass
class Assistant:
    client: anthropic.Anthropic
    model: str = CLAUDE_MODEL
    known: Sequence[str] = tuple(CLAUDE_MODELS)
    catalog: Catalog | None = None

    def models(self) -> list[dict]:
        """What there is to choose from: first the default and the others we recommend, then the
        rest of the catalog. Names and prices are known only with a catalog."""
        listed = {m["id"]: m for m in self.catalog.models()} if self.catalog else {}
        known = [i for i in self.known if i in listed or not listed]
        first = dict.fromkeys([self.model, *known])
        return [{"id": i, "recommended": True} | listed.pop(i, {}) for i in first] + [
            m | {"recommended": False} for m in listed.values()
        ]

    @classmethod
    def from_environment(cls) -> Assistant | None:
        """The first service with a key: DeepSeek, OpenCode, Claude. Without one, asking is off."""
        model = os.environ.get("METRIGLOT_AI_MODEL")
        deepseek, opencode = map(os.environ.get, ("DEEPSEEK_API_KEY", "OPENCODE_API_KEY"))
        if deepseek or opencode:
            # Claude credentials must not reach others. An explicit key keeps out the usual ones,
            # but the SDK adds these headers to every client.
            os.environ.pop("ANTHROPIC_CUSTOM_HEADERS", None)
        if deepseek:
            client = anthropic.Anthropic(api_key=deepseek, base_url=DEEPSEEK_URL, timeout=120)
            return cls(client, model or DEEPSEEK_MODEL, DEEPSEEK_MODELS)
        if opencode:
            # The same key works for both: what the Go subscription includes, or billed by use.
            url = OPENCODE_URL + ("/go" if os.environ.get("OPENCODE_PLAN") == "go" else "")
            client = anthropic.Anthropic(
                auth_token=opencode,
                base_url=f"{url}/anthropic",
                timeout=120,
                # OpenCode asks every program to say what it is.
                default_headers={"User-Agent": f"metriglot/{__version__}"},
            )
            catalog = Catalog(f"{url}/v1/models")
            return cls(client, model or OPENCODE_MODELS[0], OPENCODE_MODELS, catalog)
        if model or any(map(os.environ.get, ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"))):
            return cls(anthropic.Anthropic(timeout=120), model or CLAUDE_MODEL)
        return None

    def _session(self, conversation: str) -> dict[str, str]:
        """OpenCode wants to know which requests belong together. Go refuses them without it."""
        return {"x-opencode-session": conversation} if self.catalog else {}

    def sees(self, model: str) -> bool:
        """Whether a model reads pictures. DeepSeek does not promise it for its own service."""
        if self.catalog:
            return any(m["id"] == model and m.get("images") for m in self.models())
        return "claude" in model

    def test(self, model: str) -> None:
        """Raise an explanation if the AI service does not answer."""
        try:
            self.client.messages.create(
                model=model,
                max_tokens=2000,
                messages=[{"role": "user", "content": "Reply: ok"}],
                extra_headers=self._session(str(uuid4())),
            )
        except anthropic.AnthropicError as e:
            raise _explained(e) from e

    def answer(
        self,
        engine: Engine,
        history: list[dict],
        locale: str | None,
        model: str | None = None,
        notes: str = "",
        write: Callable[[Written, dict], dict] | None = None,
        conversation: str = "",
        results_by_id: dict[str, dict] | None = None,
        tables: dict[str, dict] | None = None,
        files: bool = False,
    ) -> Iterator[dict]:
        """Events for the page: pieces of `text` and `thinking`, `lookup`, `query` and `report`
        steps, then `done` or `error`. `thought` ends a thought, `writing` announces a report.

        `notes` is what the administrator wrote about the business. `write` stores a report with
        the results it uses, and returns its id and title. `results_by_id` are those of the last
        report, which can be used again. `tables` are those the user attached, and `files` says
        whether there is anything attached, tables or pictures.
        """
        usage = {"input": 0, "cached": 0, "output": 0}
        tools = Tools(lambda: engine)
        messages = [dict(m) for m in history]
        session = self._session(conversation or str(uuid4()))
        schemas, results_by_id = tools.schemas(), dict(results_by_id or {})
        started, dropped = time.monotonic(), 0
        if write:
            schemas.append(WRITE_REPORT)
        if tables:
            schemas.append(COMBINE)
        try:
            for _ in range(ROUNDS):
                if time.monotonic() - started > SECONDS:
                    break
                _shorten(messages)
                at, length, writing, said = time.monotonic(), 0, 0, False
                try:
                    with self.client.messages.stream(
                        model=model or self.model,
                        max_tokens=32000,
                        system=_system(engine, notes, locale, bool(write), files),
                        tools=schemas,
                        messages=messages,
                        extra_headers=session,
                    ) as stream:
                        for event in stream:
                            if event.type == "text":
                                said = True
                                yield {"type": "text", "text": event.text}
                            elif event.type == "thinking":
                                if piece := event.thinking[: max(0, THOUGHT - length)]:
                                    yield {"type": "thinking", "text": piece}
                                length += len(event.thinking)
                            elif event.type == "content_block_start":
                                at = time.monotonic()
                                if getattr(event.content_block, "name", "") == "write_report":
                                    yield {"type": "writing"}  # it takes a while
                            elif event.type == "content_block_stop":
                                if event.content_block.type == "thinking" and length:
                                    yield {"type": "thought", "ms": _since(at)}
                                elif getattr(event.content_block, "name", "") == "write_report":
                                    writing = _since(at)
                        reply = stream.get_final_message()
                except anthropic.APIConnectionError:
                    dropped += 1
                    if said or dropped > 2:  # text that people have read cannot be taken back
                        raise
                    continue
                _count(usage, reply.usage)
                if reply.stop_reason == "refusal":
                    raise MetriglotError("AI_REFUSED")
                if reply.stop_reason != "tool_use":
                    cut_off = reply.stop_reason == "max_tokens"
                    yield {"type": "done", "cut_off": cut_off, "usage": usage}
                    return
                results = []
                for block in reply.content:
                    if block.type != "tool_use":
                        continue
                    if write and block.name == "write_report":
                        output = _write(write, block.input, results_by_id)
                        if "error" not in output:
                            yield {"type": "report", "ms": writing} | output
                    elif tables and block.name == "combine":
                        at = time.monotonic()
                        step, output = _combine(engine, block.input, tables, results_by_id)
                    else:
                        at = time.monotonic()
                        output = tools.call(block.name, block.input)
                    if block.name == "query":
                        step = _step(engine, block.input, output, locale)
                    if block.name == "query" or tables and block.name == "combine":
                        output = _shortened(output)
                        if "error" not in step:
                            name = f"r{max((int(r[1:]) for r in results_by_id), default=0) + 1}"
                            results_by_id[name] = step
                            step = {"name": name} | step
                            output = {"id": name} | output
                        yield {"type": "query", "ms": _since(at)} | step
                    elif block.name in LOOKUPS and "error" not in output:
                        text = block.input.get("text") or block.input.get("field") or ""
                        yield {"type": "lookup", "text": str(text)[:200], "ms": _since(at)}
                    content = json.dumps(output, ensure_ascii=False)
                    result = {"type": "tool_result", "tool_use_id": block.id, "content": content}
                    results.append(result | {"is_error": "error" in output})
                # Complete, with the thinking blocks: the services require them.
                messages.append({"role": "assistant", "content": reply.content})
                messages.append({"role": "user", "content": results})
            yield {"type": "done", "cut_off": True, "usage": usage}
        except MetriglotError as e:
            yield {"type": "error", "error": e, "usage": usage}
        except anthropic.AnthropicError as e:
            yield {"type": "error", "error": _explained(e), "usage": usage}


def _explained(e: anthropic.AnthropicError) -> MetriglotError:
    """Provider messages may name the account, so only the kind of failure is shown."""
    if isinstance(e, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return MetriglotError("AI_KEY_REJECTED")
    status = getattr(e, "status_code", None)
    if status == 402:
        return MetriglotError("AI_NO_CREDIT")
    if status in (429, 503, 529):
        return MetriglotError("AI_BUSY")
    return MetriglotError("AI_FAILED", detail=str(status or type(e).__name__))


def _count(usage: dict[str, int], reply: anthropic.types.Usage) -> None:
    cached = reply.cache_read_input_tokens or 0
    usage["input"] += reply.input_tokens + (reply.cache_creation_input_tokens or 0) + cached
    usage["cached"] += cached
    usage["output"] += reply.output_tokens


def _since(at: float) -> int:
    return round((time.monotonic() - at) * 1000)


def _shorten(messages: list[dict]) -> None:
    """Keep a long analysis affordable: of the oldest results, only the beginning stays."""
    found = [
        block
        for m in messages
        if m["role"] == "user" and isinstance(m["content"], list)
        for block in m["content"]
        if block["type"] == "tool_result"
    ]
    size = sum(len(b["content"]) for b in found)
    if size <= READ_CHARACTERS:
        return
    for block in found[:-4]:
        if size <= READ_CHARACTERS / 2:  # some at once, because every change empties the cache
            return
        output = json.loads(block["content"])
        note = "Shortened to save space. Ask again if you need more of it."
        short = {k: output[k] for k in ("id", "error") if k in output} | {"note": note}
        if output.get("rows"):
            short |= {"rows": output["rows"][:5], "row_count": len(output["rows"])}
        text = json.dumps(short, ensure_ascii=False)
        if len(text) < len(block["content"]):
            size -= len(block["content"]) - len(text)
            block["content"] = text


def _shortened(output: dict) -> dict:
    rows = output.get("rows", [])
    if len(rows) <= READ_ROWS:
        return output
    note = f"You see the first {READ_ROWS} of {len(rows)} rows. The user sees more."
    return output | {"rows": rows[:READ_ROWS], "truncated": True, "note": note}


def _write(write: Callable, arguments: object, results: dict[str, dict]) -> dict:
    """Store a report. Mistakes are returned, so the AI can fix them."""
    try:
        return write(Written.model_validate(arguments), results)
    except ValidationError as e:
        error = e.errors()[0]
        detail = f"{'.'.join(map(str, error['loc']))}: {error['msg']}"
        return {"error": MetriglotError("REQUEST_INVALID", detail=detail).to_dict()}
    except MetriglotError as e:
        return {"error": e.to_dict()}


def _combine(
    engine: Engine, arguments: object, tables: dict[str, dict], results: dict[str, dict]
) -> tuple[dict, dict]:
    try:
        step, output = combine(engine, arguments, tables, results)
    except MetriglotError as e:
        return {"error": e.to_dict()}, {"error": e.to_dict()}
    return step | {"at": datetime.now(UTC).isoformat(timespec="seconds")}, output


def _system(
    engine: Engine, notes: str, locale: str | None, reports: bool, files: bool
) -> list[dict]:
    model = engine.model
    parts = [INSTRUCTIONS, STYLE, *([REPORT] if reports else []), *([FILES] if files else [])]
    # Shorter than describe_model: fields fit a measure table by table.
    known = model.describe(locale)
    for m in known["measures"]:
        m["field_tables"] = list(dict.fromkeys(f.partition(".")[0] for f in m.pop("fields")))
    described = json.dumps(known, ensure_ascii=False, separators=(",", ":"))
    if len(described) < 40_000:
        # Saves the AI a round of looking things up.
        parts.append(f"The complete model, so there is no need to look it up:\n{described}\n")
    if notes:
        parts.append(f"What the administrator says about this business:\n{notes}\n")
    parts.append(f"Today is {today(model)}.")
    return [
        {"type": "text", "text": "\n".join(parts), "cache_control": {"type": "ephemeral"}},
    ]


def _step(engine: Engine, arguments: object, output: dict, locale: str | None) -> dict:
    if "error" in output:
        return {"error": output["error"]}
    fields = Query.model_fields
    request = Query.model_validate({k: v for k, v in arguments.items() if k in fields and v})
    at = datetime.now(UTC).isoformat(timespec="seconds")
    return shown(engine, request, output, locale) | {"at": at}
