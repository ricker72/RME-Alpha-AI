# Security — RME Alpha AI

## Security model

- **Local-first**: Maps, preferences, and knowledge live on the user's PC.
- **AI keys in memory only**: API keys are never persisted to disk; they live in memory or environment variables (`RME_SCRIPT_CREATOR_API_KEY`, `OPENCODE_ZEN_API_KEY`, etc.).
- **MCP fail-closed**: Unauthorized operations are rejected by default. Proposal ownership gate (`RME-AI-PROPOSAL-OWNED`) prevents a second client from touching another client's proposal.
- **No telemetry**: No tracking, no analytics, no third-party data collection by the editor itself.

## Known findings (from Objetivo 2 audit)

See `docs/AUDIT_REPORT.md` for the full report with severity classification.

### Critical (remediation required)

1. `workspace_core/rendering/appearance_provider.py` — `pickle.load`/`pickle.dump` for disk cache without integrity verification.
2. `windows_secret_store.py` — Windows Credential Manager access via ctypes for IPC token.

### High (accepted by design or remediation required)

- External AI provider endpoints (Paxsenix, OpenAI, DeepSeek, Mistral, Anthropic, Gemini, Cerebras, LLM7, NVIDIA NIM) — intentional; Ollama is not viable on all hardware. Keys are user-supplied, not hardcoded.
- GitHub Releases auto-updater (`workspace_core/updater.py`) — intentional for downloading compiled binaries; checksums verified before execution.
- `subprocess` usage in CLI and update helper — argument lists used (no `shell=True`), reducing injection risk.

## Secrets handling

- No `.env` files committed.
- No hardcoded production credentials.
- `scripts/secret_guard.py` scans for credential patterns before releases.

## Reporting

Security concerns should be reported privately, not via public issues.
