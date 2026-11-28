"""Serve the throwaway UI prototype locally with one command."""

from __future__ import annotations

import http.server
import threading
import webbrowser
from functools import partial
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PORT = 8765
URL = f"http://127.0.0.1:{PORT}/app/ui_prototype.html?variant=A"


def main() -> None:
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    print(f"SkyNet Signal UI prototype: {URL}")
    print("Press Ctrl+C to stop.")
    threading.Timer(0.4, lambda: webbrowser.open(URL)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
