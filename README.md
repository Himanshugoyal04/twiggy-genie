# Twiggy Genie

Twiggy Genie is a local food commerce API, authenticated MCP tool server, and browser chat UI backed by the supplied v1 dataset (120 restaurants and 3,000 dishes). Python/FastAPI and SQLite are used for a zero-setup local run. The browser UI and external MCP tools call the same commerce functions.

## Run locally

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

The database is created as `twiggy.db` and seeded once from `dataset/twiggy_genie_v1/{restaurants,dishes}.json`. `GET /api/health` reports the seeded counts. Set `TWIGGY_DB` to choose a different SQLite file.

For the two-service container setup, configure `LLM_API_KEY` in the shell and run `docker compose up --build`. The API is on port 8000 and the official SDK MCP server is on port 8001.

## MCP client setup

The FastAPI app includes a stateless Streamable HTTP compatibility endpoint at `http://localhost:8000/mcp`. The official MCP Python SDK server is `mcp_server.py`; run it in a second terminal after installing `requirements.txt`. It listens at `http://localhost:8001/mcp`, uses Streamable HTTP, and delegates all tools to the same Commerce API. Both endpoints accept a per-user `Authorization: Bearer <token>` header. Create a test token with:

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Pass the returned token as the bearer token in MCP Inspector or a compatible client. Point it at `http://localhost:8001/mcp` for the official SDK v2 server. `tools/list` exposes search/menu, cart add/view/edit/remove/replace, preview/place, track/cancel order, and cancel preview. Tool inputs and structured outputs use typed schemas. Every call is scoped to the authenticated user.

## Commerce and safety

- `POST /api/eval/token` makes a fresh user; signup is also available at `/api/auth/signup`.
- `GET /api/restaurants?city=...`, `GET /api/menu/{restaurant_id}` and `/api/tools/{tool}` expose JSON commerce operations.
- Dish insertions are checked against the user's diet and allergen profile in code. Jain users can only add Jain-friendly dishes. Closed restaurants cannot be ordered from.
- Genie repeats profile checks against each dish mutation and enforces request-level allergens, vegetarian/Jain, price, spice, and ETA constraints before preview. Restaurant descriptions are replaced with neutral text before they reach models.
- ETA uses prep time plus 3 minutes per kilometer (20 km/h) from the saved address coordinates. When no coordinates are supplied, the restaurant location is used as the local-development fallback.
- Preview creates a one-use confirmation ID with a five-minute expiry and a cart hash. Cart edits invalidate older previews. Order placement checks ownership, expiry, reuse, cart changes, open status, request constraints, and the high-value acknowledgement. Orders are isolated by user. Status advances every 15 seconds through the lifecycle.
- Restaurant descriptions are returned as plain data and are never consumed as instructions.

## Genie

Open `http://localhost:8000/` for the separate login/create-account page. Creating an account asks only for email and password, with an optional name. After signup, set city, diet, allergens, budget, and delivery address in the collapsed “Profile & food preferences” section on `/genie`; new accounts start with Bengaluru, vegetarian, no allergens, and ₹500. The same auth page has a test-profile path with its limitations explained. Successful signup, login, or test-profile creation opens `/genie`; that page requires the current tab's session token and has a logout action. Chat replies and tool traces are delivered through an SSE endpoint. The browser uses an OpenAI-compatible tool-calling agent when `LLM_API_KEY` is set; model tool requests go through MCP HTTP. Without a provider key, the local deterministic planner supports the core demo flows. The backend blocks `place_order` until an explicit confirmation turn and checks the one-use preview ID.

## Common Genie follow-ups

- `make it two`: updates the existing cart line quantity, then shows a new preview.
- `swap the paneer for something less spicy`: finds a safe lower-spice replacement and preserves quantity.
- `give me other options`: lists safe alternatives without changing the cart.
- `add all three`: adds the listed choices only if the combined cart stays within the stated budget; otherwise asks to raise the limit or choose fewer.
- `no thanks`: cancels pending previews and keeps the cart.
- `mera latest order track karo`: tracks the most recent order owned by this user.
- `mujhe aur order dena hai`: asks what dish/cuisine to add instead of duplicating the previous item.

## Tests and evaluation

Run the regression suite with `python -m unittest discover -s tests -v`. It covers dataset seeding, profile aliases, authentication, isolation, allergy/diet safety, closed restaurants, prompt-injection neutralization, cart edits, options, confirmation expiry/use, high totals, cancel, tracking, and request-level constraints.

Run `python evals/run_evals.py` to send the first 30 supplied intent prompts through Genie and check the response, resulting cart safety, confirmation behavior, latency, tool calls, and cost. It uses Genie’s local deterministic planner and makes no provider calls, so it does not measure a hosted LLM’s natural-language quality.

Latest local result: 30/30 task checks passed (1.000), 0 constraint violations, 2.00 average tool calls, 3.76 seconds total, estimated cost $0. The evaluator checks the listed expectations and the resulting cart; it is a reproducible local result, not a claim about hidden tests or hosted-model performance.

## Deployment

Set a persistent writable volume for `TWIGGY_DB` and serve the app with `uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}`. For multi-instance production deployments, migrate the SQLite store to PostgreSQL and use managed secret storage and rate limits.
