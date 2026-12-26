"""Answers questions in the web app: the AI picks measures, Metriglot runs the queries.

Every service is reached through the Anthropic SDK, because DeepSeek and OpenCode offer the same
Messages API: https://api-docs.deepseek.com/guides/anthropic_api
OpenCode translates it for the models of others: https://opencode.ai/docs/console/api/inference
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from uuid import uuid4

import anthropic
from pydantic import ValidationError

from . import __version__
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
ROUNDS = 24
READ_ROWS = 200  # by the AI: more would cost much and explain little
STYLE = """\
Reply in the language of the user's latest question. Lead with the answer in one or two short
sentences, then add only what helps to understand it. Say which time range the numbers cover.
Write short paragraphs, or lines that start with "- ". Put the most important number in bold. Do not
use tables or headings: the page already shows every query result as a table and a chart, the
last one next to your answer. So let the last query be the one that supports the answer best.
Use the names of measures and fields, not their ids.
If the question is about why something changed, compare groups step by step to find where it
comes from, and separate what the numbers show from what is only a guess.
For a comparison use `compare` of query, and take the changes from its answer. In Chinese, a change
from the previous period is 环比, and only a change from the same period last year is 同比.
The first and last week or month of a result may be cut off by the time range. A low number there is
not a drop.
"""
REPORT = """\
When the user wants a report, review or written analysis, write one with write_report instead of
answering at length.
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
3. Then reply with one or two sentences. The page shows a link to the report, so do not repeat it.
"""
WRITE_REPORT = {
    "name": "write_report",
    "description": "Write a report with text and figures. Figures show results of your queries.",
    "input_schema": inline(Content.model_json_schema()),
}
LOOKUPS = ("describe_model", "search_model")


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
        write: Callable[[Content, dict], dict] | None = None,
        conversation: str = "",
    ) -> Iterator[dict]:
        """Events for the page: `text` pieces, `lookup`, `query` and `report` steps, then `done` or
        `error`. `writing` announces a report that is on its way.

        `notes` is what the administrator wrote about the business. `write` stores a report with
        the results it uses, and returns its id and title.
        """
        usage = {"input": 0, "cached": 0, "output": 0}
        tools = Tools(lambda: engine)
        messages = [dict(m) for m in history]
        session = self._session(conversation or str(uuid4()))
        schemas, results_by_id = tools.schemas(), {}
        if write:
            schemas.append(WRITE_REPORT)
        try:
            for _ in range(ROUNDS):
                with self.client.messages.stream(
                    model=model or self.model,
                    max_tokens=32000,
                    system=_system(engine, notes, locale, bool(write)),
                    tools=schemas,
                    messages=messages,
                    extra_headers=session,
                ) as stream:
                    for event in stream:
                        if event.type == "text":
                            yield {"type": "text", "text": event.text}
                        elif (
                            event.type == "content_block_start"
                            and getattr(event.content_block, "name", "") == "write_report"
                        ):
                            yield {"type": "writing"}  # it takes a while
                    reply = stream.get_final_message()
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
                            yield {"type": "report"} | output
                    else:
                        output = tools.call(block.name, block.input)
                    if block.name == "query":
                        step = _step(engine, block.input, output, locale)
                        yield {"type": "query"} | step
                        output = _shortened(output)
                        if "error" not in step:
                            name = f"r{len(results_by_id) + 1}"
                            results_by_id[name] = step
                            output = {"id": name} | output
                    elif block.name in LOOKUPS and "error" not in output:
                        yield {"type": "lookup", "text": str(block.input.get("text", ""))[:200]}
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


def _shortened(output: dict) -> dict:
    rows = output.get("rows", [])
    if len(rows) <= READ_ROWS:
        return output
    note = f"You see the first {READ_ROWS} of {len(rows)} rows. The user sees more."
    return output | {"rows": rows[:READ_ROWS], "truncated": True, "note": note}


def _write(write: Callable, arguments: object, results: dict[str, dict]) -> dict:
    """Store a report. Mistakes are returned, so the AI can fix them."""
    try:
        return write(Content.model_validate(arguments), results)
    except ValidationError as e:
        error = e.errors()[0]
        detail = f"{'.'.join(map(str, error['loc']))}: {error['msg']}"
        return {"error": MetriglotError("REQUEST_INVALID", detail=detail).to_dict()}
    except MetriglotError as e:
        return {"error": e.to_dict()}


def _system(engine: Engine, notes: str, locale: str | None, reports: bool) -> list[dict]:
    model = engine.model
    parts = [INSTRUCTIONS, STYLE, *([REPORT] if reports else [])]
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
    return shown(engine, request, output, locale)
