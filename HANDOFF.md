# OKX Quant System — Handoff (June 19, 2026)

## Server Access
- Host: `124.156.136.240` (Tencent Cloud Hong Kong)
- User: `ubuntu`
- SSH Key: `tmp_ssh_key_admin` (local)
- SOCKS5: `ssh -D 1080 -N -o StrictHostKeyChecking=no -o ServerAliveInterval=30 -i "key_path" ubuntu@124.156.136.240`

## Running Services

| Service | Port | PID | Start Cmd |
|---------|------|-----|-----------|
| Strategy Engine (CRV hedge) | - | check `data/run.pid` | `screen -dmS okx_quant /tmp/start_quant.sh` |
| Web Panel (FastAPI) | 8080 | - | `screen -dmS webpanel /opt/okx_quant/venv/bin/python3 -m uvicorn web.main:app --host 0.0.0.0 --port 8080` |
| ttyd (terminal web) | 7681 | - | auth: `admin:q98056q` |

## Engine Status (as of last check)
- **Live trading**: CRV-USDT-SWAP, real OKX account (flag=0)
- **Balance**: ~$224 equity, ~$202 available
- **Positions**: 778 long @0.2217 / 247 short @0.2258 (net long ~531 CRV)
- **PnL**: ~$20 realized (correct, from fee_pnl.json)
- **Grid Orders**: 4 limit orders placed (2 buy long @0.2200/0.2206, 2 sell short @0.2220/0.2226)
- **MOCA state**: strong_oscillation / calm (auto-detected)
- **No freeze warnings**: ✅ (floating loss fix active)

## Current Parameters (config.yaml / futures)
| Param | Value | Notes |
|-------|-------|-------|
| leverage | 3 | Reduced from 10x for safety |
| add_step | 0.003 | 0.3% tight grid |
| max_add_layers | 6 | Max 6 layers per side |
| add_multiplier | 1.25 | Linear: `1 + 0.25 × layer` |
| first_tp_ratio | 0.0065 | 0.65% take profit |
| final_tp_ratio | 0.013 | 1.3% final TP |
| max_margin_ratio | 0.5 | 50% equity cap |

## Architecture
```
/opt/okx_quant/
├── main.py                    ← Engine entry point
├── config/config.yaml         ← Engine config (DO NOT EDIT while running)
├── strategies/futures_hedge.py ← Core hedge strategy (799 lines)
├── core/
│   ├── engine.py              ← Main engine coordinator
│   └── moca_engine.py         ← MOCA adaptive engine
├── api/
│   ├── okx_client.py          ← OKX API wrapper
│   └── crypto_utils.py        ← Key encryption
├── utils/
│   └── database.py            ← SQLite DB (trades, equity, strategy_runs, users, api_keys, strategies)
├── web/                       ← FastAPI web panel
│   ├── main.py                ← Entry + auth middleware
│   ├── auth.py                ← Multi-user database auth
│   ├── routes.py              ← API routes (includes new multi-tenant endpoints)
│   ├── config_manager.py      ← Config file management
│   └── static/index.html      ← Frontend
├── data/
│   ├── trading.db             ← SQLite DB
│   ├── fee_pnl.json           ← PnL persistence
│   ├── keys.enc               ← Encrypted API keys
│   └── run.pid                ← Engine PID
└── logs/trading.log           ← Engine logs
```

## All Fixes Applied (Chronological)

### June 18-19 Bugfixes
| Issue | Fix | File |
|-------|-----|------|
| Freeze false alarms (fp calc) | `max(tc, 1.0)` → `max(tc, base_pos*0.5)`, threshold 18%→50% | futures_hedge.py |
| Grid placing 20 orders at once | Incremental rebuild + 30s cooldown + check existing | futures_hedge.py |
| TP closing 50% instead of exact qty | `_layer_qty_map` per-layer qty tracking | futures_hedge.py |
| Entry price calc wrong (`cost/qty`) | Weighted avg price `(old_qty*entry + qty*price)/total` | futures_hedge.py |
| Margin check wrong | `avail*0.8` → `equity*0.6` | futures_hedge.py |
| Duplicate orders on restart | `_check_add` checks existing grid levels | futures_hedge.py |
| Init creating overlapping positions | Double-check exchange before `_init_pos` | futures_hedge.py |
| No grid orders on restart with positions | `_place_initial_grid()` called from `_sync_pending_orders` | futures_hedge.py |
| `_sync_pending_orders` early return | Call `_place_initial_grid()` before `if not orders: return` | futures_hedge.py |
| Syntax error (try/except break) | Removed extra call at wrong indent level | futures_hedge.py |
| Config params aggressive | 10x→3x, 0.8%→0.3% step, 10→6 layers, exponential→linear | config.yaml |
| PnL $4880 bug (wrong entry calc) | Fixed `pos.entry` formula | futures_hedge.py |

### Database Layer (June 18)
- Added `strategy_runs` table for PID tracking
- Engine auto-creates run record on start, heartbeat every 60 ticks, stops on exit
- PnL persistence via `fee_pnl.json`

### Web Panel (June 18-19)
- New index.html with dashboard + strategy cards + config + logs
- Added `/api/strategies` and `/api/strategies/engine-status` endpoints
- Fixed: login JS error (quote nesting), API path mismatches (`/config/futures` not `/engine/config`)

### Multi-Tenant Phase 1 (June 19)
- `users` table — registration with PBKDF2 password hashing
- `user_api_keys` table — per-user OKX key storage (XOR encrypted)
- `user_strategies` table — per-user strategy config
- Auth rewritten: database-based, not hardcoded admin:q98056q
- New endpoints: register, user info, user API keys, user strategies CRUD
- Backward compatible — running engine NOT affected

## Database Schema (Multi-Tenant)
```sql
users(id, username, password_hash, email, created_ts, last_login_ts)
user_api_keys(id, user_id, exchange, api_key_enc, api_secret_enc, passphrase_enc, alias, created_ts)
user_strategies(id, user_id, api_key_id, name, symbol, leverage, base_position_usdt,
                max_add_layers, add_step, add_multiplier, first_tp_ratio, final_tp_ratio,
                max_margin_ratio, status, pid, created_ts, started_ts)
```

## Known Issues

1. **Hedge imbalance** — 778 long vs 247 short (net ~531 long). Grid orders are placed and will rebalance as price moves. Expect ~24h for full recovery.
2. **`stop_run()` not called on first engine restart** — strategy_runs record #1 (PID 765413) still shows "running". Minor DB cleanup needed.
3. **MOCA API "Parameter bar error"** — Occasional, bar format issue with 1H timeframe. Non-critical.
4. **No per-position stop loss** — Only account-level hard stop. `_hard_stop_loss` uses equity drawdown trigger.
5. **TP orders not restored on restart without `_place_initial_grid()`** — Fixed now, but existing positions may not have TP orders until new layers are added.
6. **API key encryption is basic XOR** — Needs proper AES encryption for production multi-tenant use.

## Next Steps (Suggested Priority)

### Phase 2 — Frontend + User Management
1. Registration / Login frontend pages
2. Strategy dashboard (card layout per strategy)
3. API key management in UI
4. Strategy create/edit form

### Phase 3 — Process Manager
1. `core/process_manager.py` — spawn/stop/kill per-user strategy processes
2. Each process uses user"s API keys and strategy params (not config.yaml)
3. Heartbeat + status monitoring
4. Isolated log files per user/strategy

### Phase 4 — Security + Production
1. AES encryption for user API keys (use `crypto_utils.py` properly)
2. Rate limiting per user
3. Email notifications
4. Admin panel

## Command Reference
```bash
# Engine
ssh ... "cd /opt/okx_quant && screen -dmS okx_quant /tmp/start_quant.sh"
ssh ... "cat /opt/okx_quant/data/run.pid"

# Web Panel
ssh ... "screen -dmS webpanel /opt/okx_quant/venv/bin/python3 -m uvicorn web.main:app --host 0.0.0.0 --port 8080"

# Check orders
ssh ... "cd /opt/okx_quant && /opt/okx_quant/venv/bin/python3 /tmp/check_orders.py"

# Tail logs
ssh ... "tail -50 /opt/okx_quant/logs/trading.log"

# Reload web after code changes (kills old, starts new)
ssh ... "pkill -f uvicorn; sleep 1; screen -dmS webpanel /opt/okx_quant/venv/bin/python3 -m uvicorn web.main:app --host 0.0.0.0 --port 8080"
```

## Login Credentials
- **Web Panel**: admin / q98056q (old auth still works for existing session)
- **Multi-user registration**: POST `/api/auth/register` with `{username, password, email?}`
- **ttyd terminal**: admin / q98056q
