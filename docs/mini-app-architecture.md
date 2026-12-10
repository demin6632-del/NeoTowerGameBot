# NEXUS: TOWER OF ABYSS — Telegram Mini App architecture

Status: authenticated Mini App client with player/inventory/world/quest/story/battle APIs, world movement, equipment, shared combat, atomic shop actions, and shared story choices. No database migration, environment change, merge, or deployment is included.

Reviewed source revision: `60d4853b0dcc220e56eaf7339ba508152ec921c3` on `fix/stability-world-combat-2026-12-10`.

## 1. Executive decision

Build the Mini App as a second client for the existing game, not as a second game server.

The first implementation should be served by the existing Python/aiohttp application on the existing Render web service. The Telegram bot remains available and continues to use the same gameplay modules and database. The Mini App must never maintain its own authoritative player, inventory, currency, quest, or battle state.

Recommended shape:

- Existing Telegram bot: aiogram 3.13.1.
- Existing HTTP host: aiohttp application created by `create_app()` in `main.py`.
- New client: static HTML/CSS/JavaScript under a dedicated `webapp/` directory.
- New HTTP surface: versioned same-origin routes under `/api/v1/`.
- Existing persistence: current PostgreSQL/Neon or SQLite backend through `database.py`.
- Existing game rules: reuse `battle.py`, `world.py`, `story.py`, `inventory.py`, `tower.py` and database operations. Do not copy game rules into JavaScript.

This is the smallest-risk path because the current service already runs an aiohttp web server and has a public HTTPS Render URL. A second backend or a second database is not justified for the first version.

## 2. Repository and deployment findings

At the reviewed branch head:

- `main.py` imports aiohttp and creates an aiohttp `web.Application`.
- Current routes are `/`, `/health`, `/diagnostics`, and the Telegram webhook route `/telegram/<secret-derived-path>`.
- Telegram updates are verified using the `X-Telegram-Bot-Api-Secret-Token` header before being passed to aiogram.
- The process listens on `0.0.0.0:$PORT`.
- Render service `NeoTowerGameBot` is a Python web service with start command `python main.py`, currently configured to deploy branch `main` on commits.
- The current service URL is `https://neotowergamebot.onrender.com`.
- `requirements.txt` currently contains aiogram 3.13.1, python-dotenv, and psycopg; aiohttp is imported directly by the app and is currently available through the aiogram dependency tree.
- The repository currently has no `webapp/`, `static/`, or `templates/` client directory and no Mini App/API routes.
- No current code configures a Telegram Web App menu button.

Deployment consequence: the existing Render service can host the static Mini App and API on the same origin. However, because Render currently tracks `main`, changes on this feature branch do not deploy automatically. Keep that separation. Do not change the Render branch or deployment settings as part of implementation preparation.

## 3. Existing game state and compatibility boundary

The current database schema already stores the core persistent state:

- `players`: Telegram user ID, name, hero, HP, damage, armor, level, XP, tower floor, credits, inventory, equipment, and tower completion.
- `story_progress`: current scene, story flags, completion status.
- `battle_sessions`: persisted battle snapshot and update timestamp.
- `battle_rewards`: idempotency markers for battle victory rewards.
- `daily_rewards`: last claimed daily reward key.

World position and many world/quest markers are currently represented through flags in `story_progress`; there is no separate normalized world or quest table in the reviewed schema. Quest progress is partly derived from player fields and story flags.

Important implementation constraints:

1. Do not add a second player table, web-app profile, browser inventory, browser wallet, or parallel quest store.
2. Do not add columns or tables just to make the first Mini App UI easier.
3. Treat the database as authoritative. The browser may cache display data briefly, but it must refresh after every mutation and must never award or calculate authoritative rewards.
4. Keep current bot commands and Telegram keyboards working.
5. The existing `active_battles`, `battle_locks`, and `world_locks` dictionaries are process-local. Persisted battle snapshots exist, but the in-memory maps are not a cross-instance coordination mechanism. New API handlers must not assume these dictionaries provide distributed locking.
6. Existing game actions are currently orchestrated by Telegram handlers in `main.py`. Before exposing those actions to HTTP, extract reusable domain/service functions that accept a validated user ID and action data, return structured results, and do not depend on a Telegram `Message` or `CallbackQuery` object. The bot handlers should call the same service functions after extraction.

## 4. Proposed application layout

Proposed files (not created by this architecture document):

```text
main.py
webapp/
  index.html
  assets/
    app.css
    app.js
  README.md
api/
  __init__.py
  auth.py
  routes.py
services/
  __init__.py
  player_service.py
  world_service.py
  battle_service.py
  inventory_service.py
```

The exact split can be smaller if it keeps responsibilities clear. Avoid turning this into a large framework migration. Keep the existing aiohttp host and aiogram dispatcher.

Suggested route groups:

- `GET /app` — serve the Mini App entry page.
- `GET /app/assets/...` — serve static assets.
- `GET /api/v1/me` — authenticated player summary and derived stats.
- `GET /api/v1/inventory` — inventory and equipped items.
- `GET /api/v1/world` — current coordinates/location and available exploration choices, based on existing world state.
- `GET /api/v1/quests` — quest journal derived from current player/story flags.
- `GET /api/v1/battle` — current persisted battle snapshot, if any.
- `POST /api/v1/world/move` — atomically update one coordinate from the last displayed position.
- `POST /api/v1/equipment` — equip an owned weapon/armor item or unequip all.
- `POST /api/v1/battle/action` — start/resume, attack, skill, defend, use a potion, or escape.\n- `GET /api/v1/shop` — existing shop catalogue, canonical server prices, sale prices, owned counts, and current credit balance.\n- `POST /api/v1/shop/action` — buy or sell one allowlisted item; the server selects the price and calls the existing atomic database operation.
- `GET /api/v1/story` — current saved chapter scene, narrative text, and the exact existing Telegram choice labels.
- `POST /api/v1/story/choice` — one allowlisted chapter choice, processed by the shared story service; final chapter battle choice starts the shared persisted battle.

Use JSON responses with a stable envelope, for example:

```json
{
  "ok": true,
  "data": {},
  "error": null
}
```

Errors should use meaningful HTTP status codes and stable machine-readable error codes. Never return raw database rows, stack traces, bot tokens, database URLs, webhook secrets, or internal exception details.

## 5. Telegram Mini App authentication and trust model

The browser is untrusted. A Telegram user ID, username, hero, level, credits, inventory, coordinates, action result, or reward amount supplied by JavaScript is never proof of identity or ownership.

Required authentication flow:

1. The Mini App obtains Telegram's `Telegram.WebApp.initData` from the official Telegram Web Apps SDK.
2. The client sends the raw `initData` to the backend over HTTPS, preferably in an `Authorization: tma <initData>` header.
3. The backend parses the query string, builds Telegram's documented data-check string, derives the Web App secret key using HMAC-SHA-256 with key `WebAppData` and the bot token as the message, computes the expected hash, and compares it with the supplied hash using a constant-time comparison.
4. Reject missing/invalid hashes, duplicate or malformed fields, missing user identity, invalid user JSON, and stale `auth_date`. Set and document a short maximum age (initial proposal: 10 minutes for the initial exchange); do not silently accept indefinitely old initData.
5. Only after successful validation may the server read the Telegram user ID from the validated `user` field and use it to load the existing player record.
6. If a separate application session is later introduced, it must be short-lived, signed server-side, scoped to the validated Telegram user, and revocable/rotatable. Do not store the bot token or any signing secret in the client.

Do not trust `initDataUnsafe` as authentication. It is only convenient client-side display data.

Transport and browser protections:

- Serve the app and API from the same HTTPS origin.
- Do not enable wildcard CORS. Prefer no CORS at all for the same-origin design.
- Do not expose the Telegram webhook secret or bot token to the browser.
- Add request-size limits, strict JSON/content-type checks, per-user action throttling, and safe error handling.
- Use a restrictive Content Security Policy and appropriate security headers for the app page.
- Avoid putting credentials or initData into URLs, logs, analytics, or error messages.
- For mutating routes, authenticate every request and validate action parameters server-side. Consider an explicit request nonce/idempotency key for actions that could be repeated by network retries.
- Never let the client choose an arbitrary Telegram user ID in a route or request body.

## 6. API behavior and gameplay integrity

All authoritative mutations must happen on the server and reuse the existing game logic.

Examples:

- Battle action: load the current battle session, validate action against the allowed action set, serialize the player's turn, call the same battle service used by bot callbacks, persist the updated battle snapshot, and return the resulting state. Do not accept client-supplied damage, enemy HP, player HP, or cooldown.
- World action: validate the requested direction/choice against server-generated available options, run the existing world rules, and commit reward markers and rewards together using the existing transaction helpers where applicable.
- Shop: call the existing atomic `buy_item`/`sell_item` database operations; never trust a client-supplied price.
- Equipment: call the existing `equip_item`/`unequip_item` logic after verifying item ownership and item type.
- Daily reward: call the existing atomic `claim_daily_reward` operation; never calculate or grant the reward in JavaScript.
- Story: validate the choice against the current saved scene and flags, then persist through the shared `story_service.py` used by Telegram callbacks and Mini App. Existing chapter reward markers continue to use `grant_reward_once`; replay preserves reward/world/quest flags.

For battle/world/shop mutations, ensure retries and duplicate taps cannot apply the same turn or reward twice. The current process-local locks are not sufficient for multiple server instances. Before scaling beyond one instance, add database-backed concurrency/idempotency control; do not claim cross-instance safety until it is implemented and tested.

## 7. UI direction

Visual target: premium dark-fantasy RPG interface, not a chat transcript and not a generic admin dashboard.

Core navigation:

- World — primary landing screen with location artwork/map panel, coordinates, region/biome, nearby points of interest, and clear action controls.
- Character — portrait, hero class, level, XP progress, HP, attack, armor, floor, credits.
- Inventory — readable item cards, rarity/type, quantity, equipped state, item actions.
- Battle — enemy presentation, both health bars, combat log, skill cooldown, large attack/skill/defend/potion controls.
- Quests — active/completed journal, objectives, story threads.
- Story — atmospheric scene panel, dialogue, meaningful choice cards.
- Tower — current floor, next challenge, boss/clear state.
- Trade — item catalogue and buy/sell controls with server-returned prices.

Design requirements:

- Mobile-first, responsive layout; Telegram safe areas and viewport changes must be respected.
- Clear typography, consistent spacing, restrained motion, strong contrast, and large touch targets.
- Use reusable components and explicit loading/empty/error states.
- Keep the first render fast; lazy-load large illustrations.
- Do not use decorative fake stats or placeholder rewards as if they were real game state.
- The bot remains a complete usable interface even when the Mini App is closed.

## 8. Delivery plan

Phase 0 — architecture and safety: complete.
- Audited the existing host, database shape, gameplay modules, and Render deployment boundary.
- Confirmed same-origin hosting on the existing aiohttp service.
- Added `docs/mini-app-architecture.md`.

Phase 1 — static shell and authenticated API: implemented.
- Added Telegram initData validation and same-origin read endpoints, then extended the API with bounded gameplay actions.

Phase 2 — first gameplay actions: implemented on the feature branch.
- Added a shared `combat_service.py` action layer used by both Telegram combat callbacks and Mini App HTTP actions.
- Added authenticated world movement and equipment actions.
- Added battle controls for start/resume, attack, class skill, defend, potion, and escape.
- Victory uses the existing idempotent `complete_battle_victory` database operation.
- Bot battle resumption reads the persisted snapshot so Mini App and Telegram do not diverge through stale in-memory snapshots.
- Added the `webapp/` shell and registered it on the existing aiohttp application at `/app`.
- Added server-side Telegram initData HMAC validation, duplicate-field rejection, a 10-minute maximum age, and a 60-second future-clock tolerance.
- Added authenticated endpoints for player, inventory/equipment, current world tile, the existing eight-item quest checklist, persisted battle state, shop catalogue/actions, and story scenes/choices.
- Added a shared `story_service.py` used by Telegram callbacks and Mini App, preserving existing chapter choices and reward idempotency.
- Added tests for Telegram initData validation, safe serialization, shop pricing/transactions, story choice validation, chapter progression, and replay behavior.
- Telegram menu button, database migration, and deployment have not been added.

Phase 2 — shared gameplay services:
- Shared combat and story services are implemented and used by both Telegram and Mini App.
- Shop mutations reuse the existing atomic database operations; world movement and equipment reuse existing database rules.
- Continue with explicit world encounters, NPC dialogue, and quest actions, with tests for stale choices and duplicate/retry behavior.

Phase 3 — full interface:
- Complete the world, character, inventory, quest, story, tower, trade, and battle screens; add richer NPC and encounter presentation.
- Add Telegram menu-button launch configuration only after the hosted page is ready.
- Test on Telegram Android and desktop, including viewport changes, reopen/resume, slow network, and invalid/expired auth.

Phase 4 — production release:
- Review the complete branch diff and CI.
- Confirm Render branch/auto-deploy behavior and the intended release process.
- Merge/deploy only after explicit approval. Keep database migrations out of the first release unless a separately reviewed requirement makes one unavoidable.

## 9. Acceptance criteria

The Mini App is not ready to release until all of the following are true:

- A validated Telegram account sees exactly its existing character, not a new character.
- The bot and Mini App show the same current credits, level, XP, HP, inventory, equipment, story flags, world position, and battle state.
- Changing an item or completing a turn in either interface is reflected in the other after refresh.
- Forged user IDs and forged game values are rejected or ignored.
- Invalid, expired, malformed, or replayed authentication data is rejected according to the documented policy.
- Duplicate requests cannot duplicate currency, items, rewards, or battle turns.
- Existing Telegram bot commands and callback flows still pass regression tests.
- No current player data is reset or overwritten.
- The app works on Telegram Android and desktop and degrades safely if opened outside Telegram.
- Production deployment remains unchanged until explicit approval.

## 10. Explicit non-goals for this iteration

- No database reset or data migration.
- No second game backend or second player database.
- No rewrite of the Telegram bot.
- No change to the live Render service configuration, secrets, environment variables, or deploy branch.
- No merge to `main` and no production deployment.
- The Mini App shell and authenticated gameplay APIs are implemented on the feature branch, but it is not deployed or yet launchable from the live bot.


## Mini App world actions

- The World screen exposes coordinate search, deterministic local events, and the existing Marta archive quest at the starting village.
- Actions derive coordinates from the authenticated player's persisted world position; clients cannot choose a different coordinate or submit reward amounts.
- Search rewards and event completion use the same persistent reward markers as Telegram exploration. The Marta quest reuses the existing `quest_archive_started`, `world_looted_sunken_archive`, and `quest_archive_done` flags.
- Event resolution requires a server-recorded pending event and uses the existing atomic `grant_reward_once` operation.
- World actions are serialized per user within one process. This is not a distributed lock across multiple hosting instances.


## Telegram launch entry point

- On bot startup, the default Telegram chat menu button is configured as `NEXUS` and opens the hosted `/app` route using `WebAppInfo`.
- Telegram supplies signed `initData` to the Mini App; all gameplay endpoints continue to validate it server-side.
