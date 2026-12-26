"""Answers that are being written. They go on when the reader leaves the page, and can be read
again from the start. They live in this process: a restart ends them."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from threading import Lock, Thread

from .i18n import MetriglotError

AT_ONCE = 8


@dataclass
class Answer:
    """`events` only grows, so readers need no lock: `done` is set after the last one."""

    events: list[dict] = field(default_factory=list)
    done: bool = False
    stopped: bool = False

    def write(self, source: Iterator[dict]) -> None:
        try:
            for event in source:
                self.events.append(event)
                if self.stopped:
                    source.close()  # keeps what was written so far
                    self.events.append({"type": "stopped"})
                    return
        except MetriglotError as e:
            self.events.append({"type": "error", "error": e})


class Answers:
    def __init__(self) -> None:
        self._running: dict[str, Answer] = {}
        self._lock = Lock()

    def __contains__(self, conversation: object) -> bool:
        return str(conversation) in self._running

    def get(self, conversation: object) -> Answer | None:
        return self._running.get(str(conversation))

    def start(self, events: Iterator[dict]) -> Answer:
        """The first event names the conversation."""
        if len(self._running) >= AT_ONCE:
            raise MetriglotError("AI_BUSY")
        first = next(events)
        key = str(first["conversation"]["id"])
        answer = Answer([first])
        with self._lock:
            self._running[key] = answer

        def work() -> None:
            try:
                answer.write(events)
            finally:
                # In this order, so that who reads the end can ask the next question.
                self._running.pop(key, None)
                answer.done = True

        Thread(target=work, daemon=True).start()
        return answer

    def stop(self, conversation: object) -> None:
        if answer := self.get(conversation):
            answer.stopped = True
