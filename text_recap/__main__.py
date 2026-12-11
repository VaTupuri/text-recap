"""Entry point: `text-recap` (or `python3 -m text_recap`)."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import analyze, server, slides


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="text-recap", description="Your year in iMessages, made into a slideshow. Runs only on this Mac.")
    p.add_argument("--year", type=int, default=datetime.now().year, help="year to recap (default: this year)")
    p.add_argument("--export", metavar="FILE.html", help="write a standalone slideshow file instead of opening the app")
    p.add_argument("--json", action="store_true", help="print the raw stats as JSON and exit")
    p.add_argument("--port", type=int, default=0, help="port for the local app (default: any free port)")
    p.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    a = p.parse_args(argv)

    if a.json or a.export:
        try:
            stats = analyze.analyze(a.year)
        except analyze.AccessError:
            print("Can't read Messages. Give your terminal app Full Disk Access in System Settings → "
                  "Privacy & Security, then reopen it.", file=sys.stderr)
            return 1
        if a.json:
            print(json.dumps(stats, indent=1, ensure_ascii=False, default=str))
            return 0
        page = (Path(__file__).parent / "web" / "index.html").read_text()
        data = json.dumps({"slides": slides.build(stats)}, ensure_ascii=False).replace("</", "<\\/")
        page = page.replace("/*__EMBEDDED__*/null", data)
        Path(a.export).write_text(page)
        print(f"Wrote {a.export}. Open it in any browser.")
        return 0

    server.serve(open_browser=not a.no_browser, port=a.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
