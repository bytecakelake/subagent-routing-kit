"""CLI helpers: typer app creation and pydantic argument validation.

typer handles type conversion and required options; rules across values (mutual exclusion, dependencies, ranges,
file existence) are declared in Args subclasses. typer has no pydantic integration, so command bodies call parse_args.
Validation errors become typer.BadParameter, which exits with code 2 and prints usage.
"""
import typer
from pydantic import BaseModel, ConfigDict, ValidationError


class Args(BaseModel):
    """Base for CLI argument models. Rejects unknown fields and makes values immutable."""
    model_config = ConfigDict(extra="forbid", frozen=True)


def make_app():
    # These are scripts, so turn off the completion-install options and rich formatting (boxes, color markup).
    return typer.Typer(add_completion=False, pretty_exceptions_enable=False, rich_markup_mode=None)


def _where(loc):
    if not loc:
        return ""
    name, rest = str(loc[0]), loc[1:]
    return "--" + name.replace("_", "-") + "".join(f"[{i}]" for i in rest)


def _describe(err):
    msg = err["msg"].removeprefix("Value error, ")
    if err["type"].startswith("path_"):
        msg += f": {err['input']}"
    where = _where(err["loc"])
    return f"{where}: {msg}" if where else msg


def parse_args(model, **values):
    """Validate the values with the model and return it. On violation, typer.BadParameter (exit code 2)."""
    try:
        return model(**values)
    except ValidationError as e:
        raise typer.BadParameter("; ".join(_describe(x) for x in e.errors())) from None
