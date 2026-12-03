"""REST + WebSocket routes. Admin endpoints protected; inputs validated; localhost default."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from backend.core.money import D, money_str
from backend.core.orchestrator import Orchestrator
from backend.database import repository
from backend.models import Event

router = APIRouter()

LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}


def get_orchestrator(request: Request) -> Orchestrator:
    return request.app.state.orchestrator


# ---- simple rate limiting -------------------------------------------------
class RateLimiter:
    def __init__(self, max_per_window: int = 240, window_s: float = 60.0):
        self.max_per_window = max_per_window
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> bool:
        now = time.time()
        dq = self._hits[key]
        while dq and now - dq[0] > self.window_s:
            dq.popleft()
        if len(dq) >= self.max_per_window:
            return False
        dq.append(now)
        return True


_rate = RateLimiter()


def rate_limited(request: Request) -> None:
    key = request.client.host if request.client else "unknown"
    if not _rate.check(key):
        raise HTTPException(status_code=429, detail="rate limit exceeded")


# ---- admin auth -----------------------------------------------------------
def require_admin(request: Request, orch: Orchestrator = Depends(get_orchestrator)) -> None:
    settings = orch.settings
    token = request.headers.get("X-Admin-Token")
    if settings.admin_token:
        if token != settings.admin_token:
            raise HTTPException(status_code=401, detail="invalid or missing X-Admin-Token")
        return
    # no token configured: allow loopback only
    if settings.allow_loopback_admin and request.client and request.client.host in LOOPBACK:
        return
    raise HTTPException(status_code=403, detail="admin access denied")


# ---- status ---------------------------------------------------------------
@router.get("/api/status")
async def status(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    snap = await orch.capital.snapshot(orch.usdt_cop_rate, orch.fx_source, orch.fx_ts)
    quote = None
    # last known quote for primary symbol
    if orch.settings.symbols:
        sym = orch.settings.symbols[0]
        q = repository.query_events(event_type="quote_received", limit=1)
        quote = q[-1].data_json if q else None
    agents_detail = [a.model_dump(mode="json") for a in orch.agents_info()]
    # backward-compatible `agents` map (name -> short status)
    agents_map = {a["name"]: a["state_detail"] or a["state"] for a in agents_detail}
    portfolio = snap.model_dump(mode="json")
    return {
        "app": orch.settings.app_name,
        "mode": orch.settings.mode,                       # PAPER
        "paper": True,
        "real_orders": False,
        "running": orch.running,
        "paused": orch.paused,
        "kill_switch": orch.capital.kill_switch,
        "kill_switch_reason": orch.capital.kill_switch_reason,
        "capital_cop": money_str(snap.initial_capital_cop or Decimal(0), Decimal("0.01")),
        "capital_inicial_cop": money_str(snap.initial_capital_cop or Decimal(0), Decimal("0.01")),
        "capital_disponible_cop": money_str((snap.cash_usdt - snap.reserved_usdt) * orch.usdt_cop_rate, Decimal("0.01")) if orch.usdt_cop_rate else None,
        "agents": agents_map,
        "agents_detail": agents_detail,
        "error": orch.system_errors[-1] if orch.system_errors else None,
        "quote": quote,
        "uptime_s": round(orch.uptime_s(), 1),
        "started_ts": orch.started_ts,
        "cycle": orch._cycle,
        "last_cycle_ts": orch.last_cycle_ts,
        "fx_verified": orch.fx_verified,
        "fx_source": orch.fx_source,
        "usdt_cop_rate": None if orch.usdt_cop_rate is None else str(orch.usdt_cop_rate),
        "symbols": list(orch.settings.symbols),
        "portfolio": portfolio,
    }


@router.get("/api/agents")
async def agents(orch: Orchestrator = Depends(get_orchestrator)) -> list[dict]:
    return [a.model_dump(mode="json") for a in orch.agents_info()]


@router.get("/api/agents/{agent_id}")
async def agent(agent_id: str, orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    for a in orch.agents_info():
        if a.id == agent_id.upper() or a.name.lower() == agent_id.lower():
            return a.model_dump(mode="json")
    raise HTTPException(status_code=404, detail="agent not found")


@router.get("/api/events")
async def events(
    orch: Orchestrator = Depends(get_orchestrator),
    agent: str | None = None, severity: str | None = None, type: str | None = None,
    since_ts: float | None = None, until_ts: float | None = None, limit: int = Query(200, le=2000),
) -> list[dict]:
    rows = repository.query_events(agent=agent, severity=severity, event_type=type,
                                   since_ts=since_ts, until_ts=until_ts, limit=limit)
    import json
    out = []
    for r in rows:
        out.append({
            "id": r.id, "ts": r.ts, "type": r.type, "agent": r.agent, "severity": r.severity,
            "message": r.message, "symbol": r.symbol, "data": json.loads(r.data_json or "{}"),
            "correlation_id": r.correlation_id,
        })
    return out


@router.get("/api/quote")
async def quote(symbol: str, orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    try:
        q = await orch.scanner.get_quote(symbol.upper())
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"market data unavailable: {e}")
    if q is None:
        raise HTTPException(status_code=503, detail="market data unavailable")
    return q.model_dump(mode="json")


@router.get("/api/candles")
async def candles(symbol: str, interval: str = "1m", limit: int = Query(200, le=1000),
                  orch: Orchestrator = Depends(get_orchestrator)) -> list[dict]:
    try:
        cs = await orch.scanner.get_candles(symbol.upper(), interval, limit)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"candles unavailable: {e}")
    return [c.model_dump(mode="json") for c in cs]


@router.get("/api/portfolio")
async def portfolio(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    snap = await orch.capital.snapshot(orch.usdt_cop_rate, orch.fx_source, orch.fx_ts)
    return {
        "snapshot": snap.model_dump(mode="json"),
        "positions": [p.model_dump(mode="json") for p in orch.capital.positions()],
        "usdt_cop_rate": None if orch.usdt_cop_rate is None else str(orch.usdt_cop_rate),
    }


@router.get("/api/performance")
async def performance(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    snap = await orch.capital.snapshot(orch.usdt_cop_rate, orch.fx_source, orch.fx_ts)
    return await orch.auditor.generate_report(
        snap.initial_capital_usdt, snap.equity_usdt, orch.usdt_cop_rate,
        meta={"source": "recorded_data", "generated_at": time.time()},
    )


@router.get("/api/orders")
async def orders(limit: int = 500) -> list[dict]:
    return [_order_row(r) for r in repository.list_orders(limit)]


@router.get("/api/trades")
async def trades(limit: int = 500) -> list[dict]:
    return [_trade_row(r) for r in repository.list_trades(limit)]


@router.get("/api/fills")
async def fills(limit: int = 500) -> list[dict]:
    return [_fill_row(r) for r in repository.list_fills(limit)]


@router.get("/api/ledger")
async def ledger(limit: int = 500) -> list[dict]:
    return [_ledger_row(r) for r in repository.list_ledger(limit)]


@router.get("/api/equity")
async def equity(limit: int = 1000) -> list[dict]:
    return [{"ts": s.ts, "equity_usdt": s.equity_usdt, "cash_usdt": s.cash_usdt,
             "positions_value_usdt": s.positions_value_usdt, "equity_cop": s.equity_cop}
            for s in repository.list_equity_snapshots(limit)]


@router.get("/api/fx")
async def fx(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    try:
        rate = await orch.fx.usdt_cop_rate()
        usd = await orch.fx.usdt_usd_rate()
        return {"usdt_cop": rate.model_dump(mode="json"), "usdt_usd": usd.model_dump(mode="json"),
                "fx_verified": True}
    except Exception as e:
        return {"fx_verified": False, "error": str(e)}


@router.get("/api/config")
async def config(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    s = orch.settings
    return {
        "app_name": s.app_name, "mode": s.mode, "symbols": list(s.symbols),
        "capital_inicial_cop": s.capital_inicial_cop, "candle_interval": s.candle_interval,
        "cycle_interval_s": s.cycle_interval_s, "fee_bps_taker": s.fee_bps_taker,
        "slippage_bps": s.slippage_bps, "execution_latency_ms": s.execution_latency_ms,
        "reinvest": orch.capital.reinvest, "strategy": orch.strategy.strategy_name,
        "paper": True, "real_orders": False,
        "risk": s.risk.__dict__,
    }


# ---- admin ---------------------------------------------------------------
@router.post("/api/start", dependencies=[Depends(require_admin), Depends(rate_limited)])
async def start(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    ok = await orch.start()
    if not ok:
        raise HTTPException(status_code=503, detail="capital initialization failed (verified FX unavailable); trading blocked")
    return {"running": orch.running, "mode": orch.settings.mode}


@router.post("/api/pause", dependencies=[Depends(require_admin)])
async def pause(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    await orch.pause(); return {"running": orch.running, "paused": orch.paused}


@router.post("/api/resume", dependencies=[Depends(require_admin)])
async def resume(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    await orch.resume(); return {"running": orch.running, "paused": orch.paused}


@router.post("/api/stop", dependencies=[Depends(require_admin)])
async def stop(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    await orch.stop(); return {"running": orch.running}


@router.post("/api/emergency-stop", dependencies=[Depends(require_admin)])
async def emergency_stop(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    await orch.emergency_stop("manual emergency stop via API", "admin")
    return {"kill_switch": orch.capital.kill_switch, "reason": orch.capital.kill_switch_reason}


@router.post("/api/emergency-resume", dependencies=[Depends(require_admin)])
async def emergency_resume(orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    await orch.release_emergency("admin")
    return {"kill_switch": orch.capital.kill_switch}


class CapitalConfig(BaseModel):
    capital_inicial_cop: Decimal = Field(gt=0)


@router.post("/api/config/capital", dependencies=[Depends(require_admin)])
async def set_capital(cfg: CapitalConfig, orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    if orch.capital.initialized:
        raise HTTPException(status_code=409, detail="account already initialized; initial capital is immutable once history exists")
    orch.capital.initial_capital_cop = cfg.capital_inicial_cop
    orch.settings.__dict__["capital_inicial_cop"] = money_str(cfg.capital_inicial_cop, Decimal("0.01"))  # type: ignore
    return {"capital_inicial_cop": money_str(cfg.capital_inicial_cop, Decimal("0.01")), "applied": True}


class ReinvestConfig(BaseModel):
    reinvest: bool


@router.post("/api/config/reinvest", dependencies=[Depends(require_admin)])
async def set_reinvest(cfg: ReinvestConfig, orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    orch.capital.reinvest = cfg.reinvest
    orch.capital.persist()
    return {"reinvest": orch.capital.reinvest}


# ---- websocket -----------------------------------------------------------
@router.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    orch: Orchestrator = websocket.app.state.orchestrator
    queue: asyncio.Queue = asyncio.Queue(maxsize=1000)

    async def forward(event: Event) -> None:
        try:
            queue.put_nowait(event.model_dump(mode="json"))
        except asyncio.QueueFull:
            pass

    orch.bus.subscribe(forward)
    # replay recent history
    for e in orch.bus.history(limit=50):
        await websocket.send_json(e.model_dump(mode="json"))
    try:
        while True:
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=30.0)
                await websocket.send_json(msg)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping", "ts": time.time()})
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception:
        pass
    finally:
        # best-effort unsubscribe
        try:
            orch.bus._subscribers[None].remove(forward)
        except (ValueError, KeyError):
            pass


# ---- row serializers -----------------------------------------------------
def _order_row(r) -> dict:
    import json
    return {
        "id": r.id, "client_order_id": r.client_order_id, "ts_submitted": r.ts_submitted,
        "symbol": r.symbol, "side": r.side, "order_type": r.order_type, "requested_qty": r.requested_qty,
        "requested_notional_usdt": r.requested_notional_usdt, "limit_price": r.limit_price,
        "status": r.status, "filled_qty": r.filled_qty, "remaining_qty": r.remaining_qty,
        "avg_fill_price": r.avg_fill_price, "fee_total": r.fee_total, "reject_reason": r.reject_reason,
        "signal_id": r.signal_id, "risk_decision_id": r.risk_decision_id, "strategy": r.strategy,
        "synthetic": bool(r.synthetic), "entry_reasons": json.loads(r.entry_reasons_json or "[]"),
    }


def _trade_row(r) -> dict:
    import json
    return {
        "id": r.id, "symbol": r.symbol, "side": r.side, "qty": r.qty, "entry_price": r.entry_price,
        "exit_price": r.exit_price, "entry_ts": r.entry_ts, "exit_ts": r.exit_ts, "entry_fee": r.entry_fee,
        "exit_fee": r.exit_fee, "realized_pnl": r.realized_pnl, "realized_pnl_pct": r.realized_pnl_pct,
        "entry_reasons": json.loads(r.entry_reasons_json or "[]"), "exit_reasons": json.loads(r.exit_reasons_json or "[]"),
        "strategy": r.strategy, "synthetic": bool(r.synthetic),
    }


def _fill_row(r) -> dict:
    return {
        "id": r.id, "ts": r.ts, "order_id": r.order_id, "symbol": r.symbol, "side": r.side,
        "qty": r.qty, "price": r.price, "notional": r.notional, "fee": r.fee, "fee_currency": r.fee_currency,
        "slippage_bps": r.slippage_bps, "latency_ms": r.latency_ms, "synthetic": bool(r.synthetic),
    }


def _ledger_row(r) -> dict:
    return {
        "id": r.id, "ts": r.ts, "account": r.account, "kind": r.kind, "amount": r.amount,
        "currency": r.currency, "balance_after": r.balance_after, "ref_order_id": r.ref_order_id,
        "note": r.note, "synthetic": bool(r.synthetic),
    }

# ---- backtesting ---------------------------------------------------------
class BacktestRequest(BaseModel):
    symbol: str = "BTCUSDT"
    interval: str = "1m"
    n_candles: int = Field(default=1500, le=10000, ge=100)
    strategy: str = "ema_rsi"
    strategy_params: dict | None = None
    initial_capital_usdt: Decimal = Decimal("1000")
    fee_bps_taker: float = 10.0
    slippage_bps: float = 5.0
    train_pct: float = 0.6
    validation_pct: float = 0.2


@router.post("/api/backtest", dependencies=[Depends(rate_limited)])
async def backtest(req: BacktestRequest, orch: Orchestrator = Depends(get_orchestrator)) -> dict:
    from backend.backtesting.data import fetch_history
    from backend.backtesting.engine import BacktestConfig, run_backtest
    candles = await fetch_history(req.symbol.upper(), req.interval, req.n_candles, orch.settings.binance_rest_base)
    if len(candles) < 80:
        raise HTTPException(status_code=503, detail=f"not enough historical data ({len(candles)} candles)")
    cfg = BacktestConfig(
        symbol=req.symbol.upper(), interval=req.interval, strategy_name=req.strategy,
        strategy_params=req.strategy_params, initial_capital_usdt=req.initial_capital_usdt,
        fee_bps_taker=req.fee_bps_taker, slippage_bps=req.slippage_bps,
        train_pct=req.train_pct, validation_pct=req.validation_pct,
    )
    return run_backtest(candles, cfg)
