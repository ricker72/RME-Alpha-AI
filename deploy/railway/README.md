# Railway Planner Service

## Variables

- `RME_PLANNER_TOKEN`: random secret, minimum 32 characters.
- `RME_AGENT_CORE_PATH`: `/app`.
- `RME_PLANNER_HOST`: `0.0.0.0`.
- `RME_PLANNER_TIMEOUT_SECONDS`: bounded planner timeout.
- Provider credentials: configure only the selected provider variables.

## Deploy

1. Create a Railway service from this repository.
2. Set the variables above in Railway Variables.
3. Deploy using `deploy/railway/railway.toml`.
4. Verify `GET https://SERVICE_DOMAIN/health`.
5. Configure RME with the service URL and same token.

## Contract

The service may analyze and propose. It never writes the desktop map.
RME resolves official IDs, validates OTBM, commits atomically, and renders locally.
