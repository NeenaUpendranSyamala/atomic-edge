# AtomicEdge

AtomicEdge is a Solana-focused arbitrage program designed to bundle swap transactions, submit them through Jito block engines, and record metrics for later analysis. The project includes production and mock orchestration flows, a reusable tipping model, and lightweight telemetry for tracking profitability.

## Integrated Systems
- **Jupiter Aggregator** – used to request swap quotes and assemble profitable round trips between SOL and USDC.
- **Jito Block Engine** – receives bundled transactions (tip + swaps) so validators can execute the arbitrage atomically.
- **Solana standard RPC** – queried for balance checks, account lookups, and transaction simulations.
- **Daily Ledger** – trades are appended to `daily_ledger.jsonl` via `src/ledger/transaction_report.py`, enabling downstream analytics (for example, `analyze_pnl.py`).
- **Mock UI/API** – `src/ui/server.py` exposes a simple FastAPI status endpoint that reports cumulative PnL.

## Tipping Mechanism
AtomicEdge rewards validators using a two-part model defined in `src/utils/pnl.py`:
1. **Base Tip** – a fixed lamport amount configured via `tip_base_lamports`; this covers minimum compensation for any trade.
2. **Dynamic Tip** – a percentage of the *expected* gross profit (`tip_bps`) that scales with trade edge, ensuring larger wins contribute more to validators.

The orchestrators evaluate trade viability on the base tip alone (to avoid false negatives when profit is thin) and still record the total tip (base + dynamic) for transparency. Ledger entries store both pieces.

## Repository Layout
- `config/` – YAML configuration (bundle URLs, risk rules, tip sizing).
- `src/orchestrator/main.py` – live Jito flow that signs, simulates, bundles, and logs trades.
- `src/orchestrator/mock/mock.py` – mock loop for rapid iteration without sending real bundles.
- `src/utils/pnl.py` – tipping and net-profit utilities used by both orchestrators and tests.
- `src/ledger/transaction_report.py` – append-only ledger writer with PnL totals.
- `tests/` – unit coverage for the tipping model.
- `analyze_pnl.py` – CLI helper to summarize the ledger (totals, hourly activity, projections).