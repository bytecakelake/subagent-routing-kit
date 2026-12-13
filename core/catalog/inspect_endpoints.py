#!/usr/bin/env python3
"""Look up OpenRouter model endpoints (price, supported parameters, context, status) and save them as JSON.

Queries /api/v1/models/{id}/endpoints directly with the exact model ID (including suffixes such as `:free`).
links.details in the model list snapshot is not used, because it can drop the `:free` suffix and return the paid endpoint.
Reads the public API only; no API key needed. Uses orjson and httpx (requirements.txt).

Examples:

\b
python core/catalog/inspect_endpoints.py --from-routes routes.json --out endpoints.json
python core/catalog/inspect_endpoints.py --ids openai/gpt-6-luna --ids nvidia/nemotron-3.5-super-vl:free --out endpoints.json
"""
import concurrent.futures
import pathlib
import sys
import urllib.parse
from typing import Annotated, Optional

import typer
from pydantic import Field, FilePath, model_validator

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # lets core be imported when run directly as a script

from core import cliutil, jsonio  # noqa: E402
from core.catalog import _http  # noqa: E402

BASE = "https://openrouter.ai/api/v1/models/"


def ids_from_routes(path):
    """OpenRouter-channel models in a route record list, deduplicated. Subscription-channel models are skipped, since they are not OpenRouter endpoints."""
    seen = []
    for r in jsonio.load_path(path):
        if r.get("channel") == "openrouter" and r["model"] not in seen:
            seen.append(r["model"])
    return seen


def fetch(client, model_id):
    # Keep slashes as path separators and send ':' as is.
    url = BASE + urllib.parse.quote(model_id, safe="/:") + "/endpoints"
    try:
        return {"id": model_id, "url": url, "response": jsonio.loads(_http.get_bytes(client, url))}
    except Exception as e:  # record network/HTTP errors per entry and keep going
        return {"id": model_id, "url": url, "error": _http.describe(e)}


class Args(cliutil.Args):
    ids: Optional[list[Annotated[str, Field(pattern=r"^\S+$")]]] = None
    from_routes: Optional[FilePath] = None
    out: pathlib.Path
    timeout: int = Field(gt=0)
    workers: int = Field(gt=0)

    @model_validator(mode="after")
    def _exactly_one_source(self):
        if bool(self.ids) == bool(self.from_routes):
            raise ValueError("exactly one of --ids and --from-routes is required")
        return self


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    out: Annotated[pathlib.Path, typer.Option(help="Path to write the result JSON")],
    ids: Annotated[Optional[list[str]], typer.Option(help="Exact model ID to look up. Repeat the option for several")] = None,
    from_routes: Annotated[Optional[pathlib.Path], typer.Option(help="Route record list JSON. Looks up the OpenRouter models it uses")] = None,
    timeout: Annotated[int, typer.Option(help="Request timeout (seconds)")] = 40,
    workers: Annotated[int, typer.Option(help="Number of concurrent requests")] = 6,
):
    a = cliutil.parse_args(Args, ids=ids, from_routes=from_routes, out=out, timeout=timeout, workers=workers)

    targets = a.ids or ids_from_routes(a.from_routes)
    with _http.new_client(a.timeout) as client, concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as ex:
        results = list(ex.map(lambda m: fetch(client, m), targets))
    a.out.write_text(jsonio.dumps(results, indent=True), encoding="utf-8")

    ok = 0
    for r in results:
        if "error" in r:
            print(f"{r['id']}: ERROR {r['error']}")
            continue
        ok += 1
        eps = (r["response"].get("data") or {}).get("endpoints") or []
        print(f"{r['id']}: {len(eps)} endpoint(s)")
        for e in eps[:5]:
            print("  ", jsonio.dumps({k: e.get(k) for k in ("provider_name", "tag", "status", "context_length", "pricing")}))
    print(f"records={len(results)} successful={ok}")
    if ok != len(results):
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
