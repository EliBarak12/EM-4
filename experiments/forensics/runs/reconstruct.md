# Reconstructing the user's conversation from MCP server logs

95 conversations, 246 real user messages that led to tool calls.

| variant | shown to the model | boundary F1 | Pk | exact #messages | message score 0-3 | message recovered (>=2) | specific (3) |
|---|---|---|---|---|---|---|---|
| R1 | calls + results | 0.30 | 0.30 | 27% | 1.91 | 72% | 26% |
| R2 | + timing | 0.41 | 0.27 | 29% | 1.86 | 67% | 26% |
| R3 | + timing + provenance | 0.27 | 0.30 | 22% | 1.87 | 69% | 26% |
| R2s | + timing (slow agent) | 0.54 | 0.23 | 38% | 2.00 | 78% | 27% |
| R3s | + timing + provenance (slow agent) | 0.46 | 0.26 | 35% | 1.89 | 71% | 25% |
| R4 | boundaries from the time formula, model writes the messages | 0.98 | 0.01 | 94% | 2.23 | 86% | 37% |
| R4s | same, slow agent | 0.81 | 0.16 | 51% | 2.24 | 88% | 37% |
