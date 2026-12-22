# Security, Deployment & Limitations

## Security Controls
- **Read-only exchange integration**: No API keys, private keys, trading endpoints, wallets, deposits, or withdrawals exist anywhere in the codebase.
- **SQL injection prevention**: Every SQLite query uses parameterized `?` placeholders.
- **Spreadsheet formula injection prevention**: `sanitize_excel_cell()` prefixes leading `=`, `+`, `-`, `@`, `\t`, `\r` characters with `'`.
- **Path traversal prevention**: `resolve_safe_path()` strips unsafe characters and verifies the resolved target remains inside the intended directory.
- **Upload limits**: CSV uploads enforce `MAX_UPLOAD_SIZE_MB` (default 10 MB) and required-column schema validation.
- **Bounded HTTP retries & timeouts**: Every exchange request uses explicit timeouts and bounded retries with exponential backoff and HTTP 429 `Retry-After` capping.
- **Explicit CORS & XSRF protection**: Configurable CORS origins in FastAPI; XSRF enabled in Streamlit `.streamlit/config.toml`.

## Deployment
- **Local macOS (Apple Silicon M1 Pro)**: No GPU or Redis required. Run `streamlit run app.py` and optionally `uvicorn src.api.main:app --port 8000`.
- **Docker Compose**:
  - Start: `docker compose up --build -d`
  - Stop: `docker compose down`
  - Logs: `docker compose logs -f`
  - Test inside container: `docker compose exec api pytest`
  - Optional Redis cache: `docker compose --profile cache up -d`

## Known Limitations
1. **Snapshot-based execution simulation**: Does not model queue position, hidden iceberg orders, or dynamic market-maker cancel/replace reactions.
2. **Historical L2 depth**: Public free REST APIs do not provide historical L2 order books; historical liquidity regimes use volume-based proxies (explicitly labeled).
3. **No live WebSocket streaming daemon**: Current implementation uses async concurrent REST polling with TTL caching for reliability and zero credential friction.
4. **No guaranteed profitability**: Strategy backtests are historical simulations on finite samples and do not guarantee future performance.
5. **Coinbase 4h interval**: Coinbase Advanced Trade does not expose a native 4-hour candle granularity; `4h` maps to `SIX_HOUR` and is documented in the adapter.
6. **Stablecoin separation**: `USD`, `USDT`, and `USDC` are never assumed 1:1; cross-currency routing is blocked unless quote currencies match.
