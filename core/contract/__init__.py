"""Validation of child agent reports (the output contract). The pydantic model is the runtime validator.

The source contract is core/spec/output-contract.schema.json. The JSON Schema passed to the delegation tool is that file
as is; this module keeps a model in code that reaches the same verdicts. To keep the two from drifting,
tests/test_output_contract.py checks that fields, required keys and enums match, and that verdicts agree (when jsonschema is installed).

Why the model is not generated from the schema: a pydantic-generated schema drops the conditional rules (completed needs
evidence, partial/blocked need unresolved items). Validating with that schema would lose the rules.
Why strict mode: the default (lax) mode coerces "5" to 5 and True to 1 and lets them pass.
Passing validation does not establish that the evidence or artifacts are true; the parent verifies that separately.
"""
import pathlib
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from core import jsonio

SCHEMA_PATH = pathlib.Path(__file__).resolve().parents[1] / "spec" / "output-contract.schema.json"

NonEmpty = Annotated[str, Field(min_length=1)]
END_VALUES = ("criteria met", "insufficient evidence", "permission/environment blocker", "assigned scope exhausted")


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path_or_url: NonEmpty
    check: NonEmpty


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["completed", "partial", "blocked"]
    # Not Optional: omission is allowed, but an explicit null is rejected, as in the schema (type: string).
    end: Literal[END_VALUES] = None  # type: ignore[assignment]
    result: NonEmpty
    evidence: list[Evidence]
    artifacts: list[NonEmpty] = []
    checks: list[NonEmpty] = []
    unresolved: list[NonEmpty]
    scope_changes: list[NonEmpty] = []

    @model_validator(mode="after")
    def _conditional_rules(self):
        if self.status == "completed" and not self.evidence:
            raise ValueError("completed requires at least one evidence item")
        if self.status in ("partial", "blocked") and not self.unresolved:
            raise ValueError(f"{self.status} requires at least one unresolved item")
        return self


def load_schema():
    """Read the JSON Schema to pass to the delegation tool or to review. validate() does not read this file."""
    return jsonio.load_path(SCHEMA_PATH)


def _path(loc):
    out = "$"
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out


def validate(instance):
    """Return the list of violations. An empty list means it passes."""
    try:
        Report.model_validate(instance)
    except ValidationError as e:
        return [f"{_path(err['loc'])}: {err['msg']}" for err in e.errors()]
    return []

