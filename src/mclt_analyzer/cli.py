from __future__ import annotations

import argparse
import json
from pathlib import Path

from .exporter import export_csv, export_json
from .parser import parse_log
from .server import serve


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mclt-log", description="CCO分钟采集日志分析器")
    sub = parser.add_subparsers(dest="command")
    serve_cmd = sub.add_parser("serve", help="启动本地浏览器界面")
    serve_cmd.add_argument("log", nargs="?", type=Path, help="启动时加载的日志")
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=8765)
    serve_cmd.add_argument("--no-browser", action="store_true")
    analyze_cmd = sub.add_parser("analyze", help="命令行解析日志")
    analyze_cmd.add_argument("log", type=Path)
    analyze_cmd.add_argument("--json", type=Path)
    analyze_cmd.add_argument("--csv", type=Path)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in (None, "serve"):
        serve(port=getattr(args, "port", 8765), host=getattr(args, "host", "127.0.0.1"), initial_file=getattr(args, "log", None), open_browser=not getattr(args, "no_browser", False))
        return 0
    result = parse_log(args.log)
    print(json.dumps(result.summary(), ensure_ascii=False, indent=2))
    if args.json:
        export_json(result, args.json)
    if args.csv:
        export_csv(result, args.csv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
