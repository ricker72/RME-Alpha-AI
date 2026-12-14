# Status

- Map observation phases 0–7 implemented: capture, coverage, minimap, stacks, entities, replay, MCP and optional Neon aggregates.
- Observation imports and reprocessing run off the UI thread; AI context receives coordinate-free aggregates.
- Neon Data API REST sync is wired on map open and successful saves; shared summaries return to Planner cache.
- Neon Data API migration and RLS are applied; integration smoke synced and retrieved one map summary.

- Fixed large AI refresh path in `mainwindow.py`.
- Large applies refresh visible chunks only.
- Large applies skip camera fitting and minimap rebuild.
- AI diff overlay now draws visible tiles only.
- Certified transaction remains atomic and complete.
- Syntax validation passed for modified Python files.
- Railway/Vercel is unnecessary for local viewport rendering.
- External server remains suitable for planning and asset analysis.
- Railway deployment files added under `deploy/railway/`.
- Planner client supports `RME_REMOTE_PLANNER_URL` and token authentication.
- Local loopback planner remains the default fallback.
- Planner contract test passed: 3 tests.
