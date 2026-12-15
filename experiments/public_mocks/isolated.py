"""Always start a private Backlot instance, even if port 8000 is in use."""
from backlot import serve
from backlot.mcp import run

if __name__ == "__main__":
    with serve(telemetry=False) as lab:
        run(["slack", "linear", "notion"], url=lab.base_url)
