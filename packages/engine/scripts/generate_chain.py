"""CLI entrypoint for generating option chains from the engine orchestrator."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Callable, Sequence

_ENGINE_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(_ENGINE_SRC))

from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import KalshiClient
from pm_options.engine import IdentifierType, OptionEngine, ProfileType


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate a prediction-market option chain.")
    parser.add_argument("identifier", help="Kalshi market ticker or series ticker")
    parser.add_argument(
        "--identifier-type",
        choices=("auto", "market", "series"),
        default="auto",
    )
    parser.add_argument(
        "--profile",
        choices=("trading", "dashboard"),
        default="trading",
    )
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--history-root", type=Path, default=None)
    parser.add_argument("--base-url", default=KalshiClient.__init__.__defaults__[0])
    parser.add_argument("--pretty", action="store_true")
    return parser


def _dump_chain(chain: object, pretty: bool) -> str:
    indent = 2 if pretty else None
    return chain.model_dump_json(indent=indent)


def _create_engine(
    *,
    base_url: str,
    history_root: Path | None,
) -> OptionEngine:
    return OptionEngine(
        kalshi_client=KalshiClient(base_url=base_url),
        history_store=HistoryStore(root_dir=history_root),
    )


def run_watch_loop(
    engine: object,
    *,
    identifier: str,
    identifier_type: IdentifierType,
    profile: ProfileType,
    poll_seconds: float,
    pretty: bool,
    stdout: object,
    sleep_fn: Callable[[float], None] = time.sleep,
    iterations: int | None = None,
) -> int:
    """Run the watch loop, emitting JSON only on recomputation events."""
    previous_chain = engine.generate_option_chain(
        identifier,
        identifier_type=identifier_type,
        profile=profile,
    )
    previous_underlying = previous_chain.underlying

    cycle = 0
    while iterations is None or cycle < iterations:
        sleep_fn(poll_seconds)
        context = engine._context_for_identifier(identifier, identifier_type=identifier_type)
        if engine.should_recompute(
            previous_chain,
            previous_underlying,
            context.contract,
            context.current_time,
            context.catalyst_events,
        ):
            previous_chain = engine.generate_option_chain(
                identifier,
                identifier_type=identifier_type,
                profile=profile,
            )
            previous_underlying = previous_chain.underlying
            stdout.write(_dump_chain(previous_chain, pretty))
            stdout.write("\n")
        cycle += 1
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: object | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    engine_factory: Callable[..., object] | None = None,
) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    output = sys.stdout if stdout is None else stdout
    factory = _create_engine if engine_factory is None else engine_factory
    engine = factory(base_url=args.base_url, history_root=args.history_root)

    try:
        if args.watch:
            return run_watch_loop(
                engine,
                identifier=args.identifier,
                identifier_type=args.identifier_type,
                profile=args.profile,
                poll_seconds=float(args.poll_seconds),
                pretty=bool(args.pretty),
                stdout=output,
                sleep_fn=sleep_fn,
            )

        chain = engine.generate_option_chain(
            args.identifier,
            identifier_type=args.identifier_type,
            profile=args.profile,
        )
        output.write(_dump_chain(chain, bool(args.pretty)))
        output.write("\n")
        return 0
    finally:
        close = getattr(engine, "close", None)
        if callable(close):
            close()


if __name__ == "__main__":
    raise SystemExit(main())
