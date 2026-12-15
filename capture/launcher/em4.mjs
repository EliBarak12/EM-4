#!/usr/bin/env node
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
const wheel = fileURLToPath(
  new URL("./mcp_capture-0.2.0-py3-none-any.whl", import.meta.url),
);
const child = spawn(
  "uvx",
  [
    "--from",
    wheel,
    "--with",
    "psycopg[binary]>=3.2",
    "mcp-capture",
    ...process.argv.slice(2),
  ],
  { stdio: "inherit" },
);
child.on("error", () => {
  console.error("Install uv to run EM-4 through uvx.");
  process.exitCode = 1;
});
for (const signal of ["SIGINT", "SIGTERM"])
  process.on(signal, () => child.kill(signal));
child.on("exit", (code) => {
  process.exitCode = code ?? 1;
});
