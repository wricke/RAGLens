from __future__ import annotations

import argparse
import json
import sys
from http.client import HTTPConnection
from pathlib import Path

from .core import analyze, read_jsonl
from .diagnostics import diagnose
from .report import asset, render_html


def demo(k=3):
    return analyze(
        read_jsonl(asset("demo.jsonl")), baseline=read_jsonl(asset("baseline.jsonl")), k=k
    )


def main(argv=None):
    from . import __version__

    parser = argparse.ArgumentParser(prog="raglens", description="Offline RAG evidence diagnostics")
    parser.add_argument("--version", action="version", version=f"RAGLens {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Run the local JSONL workbench")
    serve.add_argument("--port", type=int, default=8790)
    serve.add_argument("--open", action="store_true")
    for mode in ("demo", "analyze", "diagnose"):
        p = commands.add_parser(mode)
        if mode == "diagnose":
            p.add_argument(
                "file",
                type=Path,
                nargs="?",
                help="Unlabeled JSONL, defaults to the built-in example",
            )
            p.add_argument("--fail-on", action="append", choices=("fact", "signal"), default=[])
        if mode == "analyze":
            p.add_argument("file", type=Path)
            p.add_argument("--baseline", type=Path)
            p.add_argument("--fail-under", type=float, metavar="MIN_COVERAGE")
            p.add_argument("--fail-on-regression", action="store_true")
        p.add_argument("-k", "--top-k", type=int, default=5 if mode == "analyze" else 3)
        p.add_argument("-o", "--output", type=Path, default=Path("reports") / (mode + ".html"))
        p.add_argument("--json", type=Path, metavar="FILE")
    args = parser.parse_args(argv)
    try:
        if args.command == "serve":
            from .server import serve_local

            try:
                serve_local(args.port, args.open)
            except OSError:
                if not args.open or not args.port:
                    raise
                import webbrowser

                conn = HTTPConnection("127.0.0.1", args.port, timeout=1)
                try:
                    conn.request("GET", "/api/v1/health")
                    response = conn.getresponse()
                    if (
                        response.status != 200
                        or json.loads(response.read()).get("version") != __version__
                    ):
                        raise OSError("Port is occupied. Use --port 0 for a free port.")
                    webbrowser.open(f"http://127.0.0.1:{args.port}/")
                finally:
                    conn.close()
            return 0
        outputs = [p.resolve() for p in (args.output, args.json) if p]
        if len(set(outputs)) != len(outputs):
            raise ValueError("HTML and JSON output files must differ")
        if any(
            p and p.resolve() in outputs
            for p in (getattr(args, "file", None), getattr(args, "baseline", None))
        ):
            raise ValueError("cannot overwrite an input file")
        if args.command == "diagnose":
            rows = read_jsonl(
                args.file.read_text(encoding="utf8") if args.file else asset("unlabeled.jsonl")
            )
            report = diagnose(rows, k=args.top_k)
        elif args.command == "analyze":
            if args.fail_on_regression and not args.baseline:
                raise ValueError("--fail-on-regression requires --baseline")
            if args.fail_under is not None and not 0 <= args.fail_under <= 1:
                raise ValueError("--fail-under must be between 0 and 1")
            old = read_jsonl(args.baseline.read_text(encoding="utf8")) if args.baseline else None
            report = analyze(
                read_jsonl(args.file.read_text(encoding="utf8")), baseline=old, k=args.top_k
            )
        else:
            report = demo(args.top_k)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(render_html(report), encoding="utf8")
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        summary = report["summary"]
        if args.command == "diagnose":
            print(
                f"{summary['queries']} traces | {summary['flagged']} flagged | {summary['signals']} with review signals"
            )
            print(args.output.resolve())
            return int(
                any(i["kind"] in args.fail_on for row in report["cases"] for i in row["issues"])
            )
        print(
            f"{summary['queries']} queries | coverage {summary['coverage']:.2%} | ranked recall@{report['k']} {summary['rank_recall']:.2%} | MRR {summary['rr']:.4f}"
        )
        print(args.output.resolve())
        if args.command == "analyze":
            if args.fail_on_regression and summary["regressed"]:
                print(f"{summary['regressed']} queries regressed", file=sys.stderr)
                return 1
            if args.fail_under is not None and summary["coverage"] < args.fail_under:
                print("Coverage below threshold", file=sys.stderr)
                return 1
        return 0
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        print(f"raglens: {exc}", file=sys.stderr)
        return 2
