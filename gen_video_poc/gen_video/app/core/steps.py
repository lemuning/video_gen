import logging
import time
from dataclasses import dataclass
from typing import Any, Generic, Optional, TypeVar

from .run_context import RunContext


logger = logging.getLogger(__name__)

I = TypeVar("I")
O = TypeVar("O")


@dataclass
class StepResult(Generic[O]):
    output: O
    elapsed_ms: int


class Step(Generic[I, O]):
    name: str = "step"

    def run(self, ctx: RunContext, step_input: I) -> StepResult[O]:
        ctx.record_event({"type": "step_start", "step": self.name})
        start = time.time()
        try:
            out = self._run(ctx, step_input)
            elapsed_ms = int((time.time() - start) * 1000)
            ctx.record_event({"type": "step_end", "step": self.name, "elapsed_ms": elapsed_ms, "status": "ok"})
            logger.info("step ok", extra={"step": self.name, "elapsed_ms": elapsed_ms})
            return StepResult(output=out, elapsed_ms=elapsed_ms)
        except Exception as e:
            elapsed_ms = int((time.time() - start) * 1000)
            ctx.record_event(
                {
                    "type": "step_end",
                    "step": self.name,
                    "elapsed_ms": elapsed_ms,
                    "status": "error",
                    "error": repr(e),
                }
            )
            logger.exception("step failed", extra={"step": self.name, "elapsed_ms": elapsed_ms})
            raise

    def _run(self, ctx: RunContext, step_input: I) -> O:
        raise NotImplementedError

