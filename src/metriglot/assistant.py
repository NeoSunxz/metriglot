"""Answers questions on the Ask page: the AI picks measures, Metriglot runs the queries.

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
ROUNDS = 8
SHOWN_ROWS = 100
STYLE = """\
Reply in the language of the user's latest question. Lead with the answer in one or two short
sentences, then add only what helps to understand it. Say which time range the numbers cover.
Write short paragraphs, or lines that start with "- ". Do not use tables or headings: the page
already shows every query result as a table. Use the names of measures and fields, not their ids.
If the question is about why something changed, compare groups step by step to find where it
comes from, and separate what the numbers show from what is only a guess.
"""


@dataclass
class Assistant:
    client: anthropic.Anthropic
    model: str = CLAUDE_MODEL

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

    def answer(self, engine: Engine, history: list[dict], locale: str | None) -> Iterator[dict]:
        """Events for the page: `text` pieces, finished `query` steps, then `done` or `error`."""
        tools = Tools(lambda: engine)
        messages = [dict(m) for m in history]
        try:
            for _ in range(ROUNDS):
                with self.client.messages.stream(
                    model=self.model,
                    max_tokens=32000,
                    system=_system(engine),
                    tools=tools.schemas(),
                    messages=messages,
                ) as stream:
                    for text in stream.text_stream:
                        yield {"type": "text", "text": text}
                    reply = stream.get_final_message()
                if reply.stop_reason == "refusal":
                    raise MetriglotError("AI_REFUSED")
                if reply.stop_reason != "tool_use":
                    yield {"type": "done", "cut_off": reply.stop_reason == "max_tokens"}
                    return
                results = []
                for block in reply.content:
                    if block.type != "tool_use":
                        continue
                    output = tools.call(block.name, block.input)
                    if block.name == "query":
                        yield {"type": "query"} | _step(engine, block.input, output, locale)
                    content = json.dumps(output, ensure_ascii=False)
                    result = {"type": "tool_result", "tool_use_id": block.id, "content": content}
                    results.append(result | {"is_error": "error" in output})
                # Complete, with the thinking blocks: DeepSeek and Claude both require them.
                messages.append({"role": "assistant", "content": reply.content})
                messages.append({"role": "user", "content": results})
            yield {"type": "done", "cut_off": True}
        except MetriglotError as e:
            yield {"type": "error", "error": e}
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            yield {"type": "error", "error": MetriglotError("AI_KEY_REJECTED")}
        except anthropic.AnthropicError as e:
            # Provider messages may name the account, so only the kind of failure is shown.
            status = getattr(e, "status_code", None)
            if status == 402:
                error = MetriglotError("AI_NO_CREDIT")
            elif status in (429, 503, 529):
                error = MetriglotError("AI_BUSY")
            else:
                error = MetriglotError("AI_FAILED", detail=str(status or type(e).__name__))
            yield {"type": "error", "error": error}


def _system(engine: Engine) -> list[dict]:
    model = engine.model
    parts = [INSTRUCTIONS, STYLE]
    described = json.dumps(model.describe(), ensure_ascii=False)
    if len(described) < 40_000:
        # Saves the AI a round of looking things up.
        parts.append(f"This is what describe_model returns:\n{described}\n")
    parts.append(f"Today is {datetime.now(ZoneInfo(model.timezone)).date()}.")
    return [
        {"type": "text", "text": "\n".join(parts), "cache_control": {"type": "ephemeral"}},
    ]


def _step(engine: Engine, arguments: object, output: dict, locale: str | None) -> dict:
    """What the page shows about a query: the request in the reader's language, rows and SQL."""
    if "error" in output:
        return {"error": output["error"]}
    fields = Query.model_fields
    request = Query.model_validate({k: v for k, v in arguments.items() if k in fields and v})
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
