"""Answers questions in the web app: the AI picks measures, Metriglot runs the queries.

DeepSeek and Claude are both reached through the Anthropic SDK, because DeepSeek offers the same
Messages API: https://api-docs.deepseek.com/guides/anthropic_api
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import anthropic
import sqlglot

from .compiler import Query, compile_query
from .engine import Engine
from .i18n import MetriglotError
from .tools import INSTRUCTIONS, Tools

DEEPSEEK_URL = "https://api.deepseek.com/anthropic"
DEEPSEEK_MODEL = "deepseek-flash"
CLAUDE_MODEL = "claude-opus-5-5"
DEEPSEEK_MODELS = ["deepseek-flash", "deepseek-v4-pro"]
CLAUDE_MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
ROUNDS = 12
SHOWN_ROWS = 1000  # to people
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
"""


@dataclass
class Assistant:
    client: anthropic.Anthropic
    model: str = CLAUDE_MODEL

    @property
    def models(self) -> list[str]:
        """What administrators and members may choose from. The first one is the default."""
        deepseek = "deepseek" in str(self.client.base_url) or self.model.startswith("deepseek")
        known = DEEPSEEK_MODELS if deepseek else CLAUDE_MODELS
        return list(dict.fromkeys([self.model, *known]))

    @classmethod
    def from_environment(cls) -> Assistant | None:
        """DeepSeek if its key is set, otherwise Claude if its credentials are, otherwise off."""
        model = os.environ.get("METRIGLOT_AI_MODEL")
        if key := os.environ.get("DEEPSEEK_API_KEY"):
            # Claude credentials must not reach DeepSeek. An explicit key keeps out the usual ones,
            # but the SDK adds these headers to every client.
            os.environ.pop("ANTHROPIC_CUSTOM_HEADERS", None)
            client = anthropic.Anthropic(api_key=key, base_url=DEEPSEEK_URL, timeout=120)
            return cls(client, model or DEEPSEEK_MODEL)
        if model or any(map(os.environ.get, ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"))):
            return cls(anthropic.Anthropic(timeout=120), model or CLAUDE_MODEL)
        return None

    def test(self, model: str) -> None:
        """Raise an explanation if the AI service does not answer."""
        try:
            self.client.messages.create(
                model=model, max_tokens=2000, messages=[{"role": "user", "content": "Reply: ok"}]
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
    ) -> Iterator[dict]:
        """Events for the page: `text` pieces, `lookup` and `query` steps, then `done` or `error`.

        `notes` is what the administrator wrote about the business.
        """
        usage = {"input": 0, "cached": 0, "output": 0}
        tools = Tools(lambda: engine)
        messages = [dict(m) for m in history]
        try:
            for _ in range(ROUNDS):
                with self.client.messages.stream(
                    model=model or self.model,
                    max_tokens=32000,
                    system=_system(engine, notes, locale),
                    tools=tools.schemas(),
                    messages=messages,
                ) as stream:
                    for text in stream.text_stream:
                        yield {"type": "text", "text": text}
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
                    output = tools.call(block.name, block.input)
                    if block.name == "query":
                        yield {"type": "query"} | _step(engine, block.input, output, locale)
                        output = _shortened(output)
                    elif "error" not in output:
                        yield {"type": "lookup", "text": str(block.input.get("text", ""))[:200]}
                    content = json.dumps(output, ensure_ascii=False)
                    result = {"type": "tool_result", "tool_use_id": block.id, "content": content}
                    results.append(result | {"is_error": "error" in output})
                # Complete, with the thinking blocks: DeepSeek and Claude both require them.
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


def _system(engine: Engine, notes: str, locale: str | None) -> list[dict]:
    model = engine.model
    parts = [INSTRUCTIONS, STYLE]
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
    parts.append(f"Today is {datetime.now(ZoneInfo(model.timezone)).date()}.")
    return [
        {"type": "text", "text": "\n".join(parts), "cache_control": {"type": "ephemeral"}},
    ]


def _step(engine: Engine, arguments: object, output: dict, locale: str | None) -> dict:
    if "error" in output:
        return {"error": output["error"]}
    fields = Query.model_fields
    request = Query.model_validate({k: v for k, v in arguments.items() if k in fields and v})
    return shown(engine, request, output, locale)


def shown(engine: Engine, request: Query, output: dict, locale: str | None) -> dict:
    """What people see of a query: columns named in their language, rows and readable SQL."""
    compiled = compile_query(engine.model, request, locale)
    sql = compiled.sql
    for name, value in compiled.params.items():
        literal = str(value).replace("'", "''")
        sql = sql.replace(f"%({name})s", f"'{literal}'")
    return {
        "request": request.model_dump(mode="json", exclude_defaults=True),
        "columns": compiled.columns,
        "rows": output["rows"][:SHOWN_ROWS],
        "truncated": output["truncated"] or len(output["rows"]) > SHOWN_ROWS,
        "sql": sqlglot.transpile(sql, read="postgres", write="postgres", pretty=True)[0],
    }
