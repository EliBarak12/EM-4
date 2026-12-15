"""Create local secrets without printing them or overwriting an existing file."""

import os
import secrets
import sys
from urllib.parse import urlsplit

if len(sys.argv) != 2 or urlsplit(sys.argv[1]).scheme not in ("http", "https"):
    raise SystemExit("Pass the upstream server URL, e.g. https://mcp.deepwiki.com/mcp")
url = sys.argv[1]
if urlsplit(url).username or not urlsplit(url).hostname or any(c in url for c in "\n\r$?# "):
    raise SystemExit("Supply a URL without credentials, query, whitespace or fragment")
with os.fdopen(os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    for key in ("POSTGRES_PASSWORD", "MCP_CAPTURE_SALT", "MCP_CAPTURE_PROXY_TOKEN", "MCP_CAPTURE_UI_TOKEN"):
        print(key + "=" + secrets.token_hex(32), file=f)
    print("MCP_UPSTREAM=" + url, file=f)
