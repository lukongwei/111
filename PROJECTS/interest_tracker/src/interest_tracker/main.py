"""Command-line entry point for manual Workspace experiments."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .benchmarks import format_report, run_suite, save_report
from .config import load_config
from .importers import sample_items
from .service import InterestService
from .queries import InterestQuery


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Track interests and inspect deterministic recommendations")
    parser.add_argument("--data-file", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("--title", required=True)
    add.add_argument("--text", required=True)
    add.add_argument("--tags", default="")
    add.add_argument("--source", default="manual")
    sub.add_parser("sample")
    recommend = sub.add_parser("recommend")
    recommend.add_argument("--limit", type=int, default=None)
    recommend.add_argument("--tag", action="append", default=[])
    recommend.add_argument("--include-completed", action="store_true")
    report = sub.add_parser("report")
    report.add_argument("--limit", type=int, default=None)
    sub.add_parser("validate")
    sub.add_parser("profile")
    sub.add_parser("metrics")
    events = sub.add_parser("events")
    events.add_argument("--item-id", default=None)
    query = sub.add_parser("query")
    query.add_argument("--text", default="")
    query.add_argument("--tag", default=None)
    query.add_argument("--source", default=None)
    similar = sub.add_parser("similar")
    similar.add_argument("item_id")
    similar.add_argument("--limit", type=int, default=5)
    activity = sub.add_parser("activity")
    activity.add_argument("item_id")
    context = sub.add_parser("context")
    context.add_argument("task")
    context.add_argument("--limit", type=int, default=5)
    context.add_argument("--max-characters", type=int, default=4000)
    benchmark = sub.add_parser("benchmark")
    benchmark.add_argument("--output", type=Path, default=None)
    view = sub.add_parser("view")
    view.add_argument("item_id")
    complete = sub.add_parser("complete")
    complete.add_argument("item_id")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    service = InterestService(load_config(args.data_file))
    if args.command == "add":
        result = service.add_item(args.title, args.text, args.tags, args.source).to_record()
    elif args.command == "sample":
        result = {"imported": service.import_items(sample_items())}
    elif args.command == "recommend":
        result = [item.to_dict() for item in service.recommend(args.limit, set(args.tag), args.include_completed)]
    elif args.command == "report":
        result = service.report(args.limit)
    elif args.command == "validate":
        result = service.validate_storage()
    elif args.command == "profile":
        result = service.profile().as_dict()
    elif args.command == "metrics":
        result = service.metrics().as_dict()
    elif args.command == "events":
        result = [event.to_record() for event in service.events_for(args.item_id)]
    elif args.command == "query":
        tags = (args.tag,) if args.tag else ()
        result = [item.to_record() for item in service.query(InterestQuery(args.text, tags, args.source))]
    elif args.command == "similar":
        result = [match.to_dict() for match in service.similar(args.item_id, args.limit)]
    elif args.command == "activity":
        result = service.activity(args.item_id).to_dict()
    elif args.command == "context":
        result = service.context(args.task, args.limit, args.max_characters).to_dict()
    elif args.command == "benchmark":
        report = run_suite(service)
        if args.output is not None:
            save_report(report, args.output)
        result = {"summary": format_report(report), "report": report.to_dict()}
    elif args.command == "view":
        result = service.mark_viewed(args.item_id).to_record()
    else:
        result = service.complete(args.item_id).to_record()
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
