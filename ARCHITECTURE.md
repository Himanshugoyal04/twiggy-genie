# Architecture

```text
Genie browser ── SSE chat response ── OpenAI-compatible tool planner ── MCP HTTP ─┐
External MCP client ── official SDK Streamable HTTP ─────────┼── Commerce API ── SQLite
                                                            └── seeded restaurant and dish catalog
```

`app.py` contains the FastAPI routes, authentication, SQLite schema and seed logic, commerce rules, a stateless Streamable HTTP compatibility surface, and browser UI. `/` is the standalone login/create-account page and includes a clearly labelled limited test profile. Successful auth navigates to `/genie`, which requires a session token held in the current browser tab. `/api/genie/chat/stream` streams reply deltas and tool trace events as SSE after the planner returns. `mcp_server.py` is the official MCP Python SDK Streamable HTTP service; it forwards typed tool calls to the Commerce API while passing through the bearer token. Genie uses an OpenAI-compatible tool-calling loop and sends model-requested tool calls to the MCP HTTP endpoint. In no-key demo mode it uses the same commerce functions directly. The API resolves bearer tokens into a database user before any operation. Carts, confirmations, and orders are always filtered by that user's ID.

`preview_order` hashes the current cart and writes an expiring confirmation row. `place_order` requires the same user, a matching cart hash, an unused and unexpired confirmation, and valid restaurant state. The ID is a server-side capability and cannot be guessed from client-side conversation state. Adding or changing cart contents invalidates the preview. Each placed order snapshots its dish IDs, quantities, and unit prices in `order_items`; `order_history` and Genie’s “usual” handler use this data and re-check current diet, allergy, open-restaurant, and budget constraints before adding anything.

Diet and allergen checks occur inside `add_to_cart`, regardless of agent behavior. Menu results expose eligibility as a convenience, but the server repeats validation at mutation time. Restaurant descriptions are never interpolated into system or developer prompts.

ETA is prep minutes plus travel minutes derived from haversine distance at 20 km/h. For local test tokens without coordinates, distance defaults to zero because the brief's token contract does not include an address. A profile can include `lat`, `lng`, and `address` to enable distance-based ETA.

The order simulator derives status from elapsed time after placement: one stage every 15 seconds by default. `GET /api/orders/{id}/stream` sends authenticated SSE updates whenever the status changes and ends at delivery/cancellation. The browser starts this stream after an order is placed. `TWIGGY_ORDER_STAGE_SECONDS` can shorten the simulator in local tests. Cancellation is allowed only in PLACED or ACCEPTED.
