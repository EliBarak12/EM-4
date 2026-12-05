"""Run one mock server with passive capture:  python serve.py gmail 8781"""
import sys

import uvicorn

from capture import IntentCapture
from servers import gmail, notion, salary, shop

MODS = {"gmail": gmail, "shop": shop, "notion": notion, "salary": salary}

if __name__ == "__main__":
    name, port = sys.argv[1], int(sys.argv[2])
    server = MODS[name].build()
    server.middleware.append(IntentCapture("logs/calls.jsonl", server=name))  # <- the whole integration
    uvicorn.run(server.streamable_http_app(), host="127.0.0.1", port=port, log_level="warning")
