"""Historical replay sessions and hypothetical paper trading."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Protocol
from uuid import uuid4

from pm_options.models import Option, OptionChain, PaperFill, PaperOrderSide, PaperPortfolio, PositionSide
from pm_options.risk import apply_fill
from pm_options.risk.margin import portfolio_margin_requirement
from pm_options.risk._config import get_risk_config_value

from pm_options_api.paper_store import (
    CreatePaperReplaySessionRequest,
    PaperReplayOrder,
    PaperReplayOrderRequest,
    PaperReplayOrderResult,
    PaperReplayOrderStatus,
    PaperReplaySeekRequest,
    PaperReplaySession,
    PaperOrderType,
)


class _Engine(Protocol):
    history_store: object

    def now_fn(self) -> datetime: ...


class _MarketService(Protocol):
    async def get_chain(self, ticker: str, profile: str = "trading") -> OptionChain: ...


def _initial_replay_cash() -> float:
    return float(get_risk_config_value("paper_trading", "initial_cash", default=10000.0))


def _signed_quantity(side: PositionSide, quantity: int) -> int:
    return quantity if side == PositionSide.LONG else -quantity


class ReplayLifecycleError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class ReplayService:
    """In-memory replay sessions that never touch the live paper account."""

    def __init__(self, *, engine: _Engine, market_service: _MarketService) -> None:
        self.engine = engine
        self.market_service = market_service
        self._sessions: dict[str, PaperReplaySession] = {}
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def _now(self) -> datetime:
        return self.engine.now_fn().astimezone(timezone.utc)

    def _range_window(self, range_key: str) -> timedelta:
        ranges = {
            "1h": timedelta(hours=1),
            "4h": timedelta(hours=4),
            "1d": timedelta(days=1),
            "1w": timedelta(weeks=1),
        }
        try:
            return ranges[range_key]
        except KeyError as exc:  # pragma: no cover - validated higher up
            raise ReplayLifecycleError(422, "range must be one of 1h, 4h, 1d, 1w") from exc

    def _contract_points(self, ticker: str, *, range_key: str) -> tuple[datetime, datetime]:
        now = self._now()
        start = now - self._range_window(range_key)
        history = [
            point for point in self.engine.history_store.load_price_history(ticker)
            if start <= point.timestamp <= now
        ]
        if not history:
            raise ReplayLifecycleError(404, "No historical replay window is available for this market yet.")
        return history[0].timestamp, history[-1].timestamp

    def _find_snapshot(self, option: Option, cursor_time: datetime):
        points = self.engine.history_store.load_option_history(
            option.underlying.ticker,
            expiry=option.expiry,
            strike=option.strike,
            option_type=option.option_type.value,
        )
        latest = None
        for point in points:
            if point.timestamp <= cursor_time:
                latest = point
            else:
                break
        return latest

    def _find_option_in_chain(
        self,
        chain: OptionChain,
        *,
        expiry: datetime,
        strike: float,
        option_type: OptionType,
    ) -> Option | None:
        for row in chain.calls + chain.puts:
            for pricing in row:
                if (
                    pricing.option.expiry == expiry
                    and pricing.option.strike == float(strike)
                    and pricing.option.option_type == option_type
                ):
                    return pricing.option
        return None

    def _remark_portfolio(self, portfolio: PaperPortfolio, cursor_time: datetime) -> PaperPortfolio:
        positions = []
        unrealized = 0.0
        delta = gamma = vega = theta = 0.0
        warnings: list[str] = []
        notionals: dict[str, float] = {}
        categories: dict[str, float] = {}
        for position in portfolio.positions:
            snapshot = self._find_snapshot(position.option, cursor_time)
            if snapshot is None:
                mark_price = position.mark_price if position.mark_price is not None else position.avg_entry_price
                warnings.append(
                    f"Missing replay mark for {position.option.underlying.ticker} {position.option.option_type.value} {position.option.strike:.2f}"
                )
            else:
                mark_price = snapshot.bid if position.side == PositionSide.LONG else snapshot.ask
                signed_quantity = _signed_quantity(position.side, position.quantity)
                delta += float(snapshot.delta * signed_quantity)
                gamma += float(snapshot.gamma * signed_quantity)
                vega += float(snapshot.vega * signed_quantity)
                theta += float(snapshot.theta * signed_quantity)
            signed_position = _signed_quantity(position.side, position.quantity)
            unrealized += float((mark_price - position.avg_entry_price) * signed_position)
            notional = abs(mark_price * position.quantity)
            key = "|".join(
                [
                    position.option.underlying.ticker,
                    position.option.expiry.isoformat(),
                    position.option.option_type.value,
                    f"{float(position.option.strike):.10f}",
                ]
            )
            notionals[key] = notionals.get(key, 0.0) + notional
            category = position.option.underlying.category
            categories[category] = categories.get(category, 0.0) + notional
            positions.append(
                position.model_copy(
                    update={
                        "mark_price": float(mark_price),
                        "last_marked_at": cursor_time,
                    }
                )
            )
        total_abs = float(sum(notionals.values()))
        concentration_by_contract = {
            key: value / total_abs for key, value in notionals.items()
        } if total_abs > 0 else {}
        concentration_by_category = {
            key: value / total_abs for key, value in categories.items()
        } if total_abs > 0 else {}
        marked = portfolio.model_copy(
            update={
                "positions": positions,
                "reserved_margin": portfolio_margin_requirement(portfolio.model_copy(update={"positions": positions})),
                "unrealized_pnl": float(unrealized),
                "aggregate_delta": float(delta),
                "aggregate_gamma": float(gamma),
                "aggregate_vega": float(vega),
                "aggregate_theta": float(theta),
                "concentration_by_contract": concentration_by_contract,
                "concentration_by_category": concentration_by_category,
                "warnings": warnings,
                "last_updated": cursor_time,
            }
        )
        return marked

    def _append_recent_order(self, session: PaperReplaySession, order: PaperReplayOrder) -> list[PaperReplayOrder]:
        return [order, *[candidate for candidate in session.recent_orders if candidate.order_id != order.order_id]][:25]

    def _marketable(self, order: PaperReplayOrder, snapshot) -> bool:
        if order.order_type == PaperOrderType.MARKET:
            return True
        if order.limit_price is None:
            return False
        if order.side == PaperOrderSide.BUY:
            return float(order.limit_price) >= float(snapshot.ask)
        return float(order.limit_price) <= float(snapshot.bid)

    def _fill_price(self, order: PaperReplayOrder, snapshot) -> float:
        if order.side == PaperOrderSide.BUY:
            return float(snapshot.ask)
        return float(snapshot.bid)

    async def create_session(self, request: CreatePaperReplaySessionRequest) -> PaperReplaySession:
        await self.market_service.get_chain(request.ticker, profile="trading")
        window_start, window_end = self._contract_points(request.ticker, range_key=request.range)
        created_at = self._now()
        portfolio = PaperPortfolio(
            cash=_initial_replay_cash() if request.initial_cash is None else float(request.initial_cash),
            last_updated=window_start,
        )
        session = PaperReplaySession(
            session_id=str(uuid4()),
            ticker=request.ticker,
            range=request.range,
            window_start=window_start,
            window_end=window_end,
            cursor_time=window_start,
            portfolio=self._remark_portfolio(portfolio, window_start),
            working_orders=[],
            recent_orders=[],
            created_at=created_at,
            updated_at=created_at,
        )
        self._sessions[session.session_id] = session
        return session

    def get_session(self, session_id: str) -> PaperReplaySession:
        session = self._sessions.get(session_id)
        if session is None:
            raise ReplayLifecycleError(404, "Replay session not found")
        return session

    async def delete_session(self, session_id: str) -> None:
        if self._sessions.pop(session_id, None) is None:
            raise ReplayLifecycleError(404, "Replay session not found")

    async def _fill_replay_order(self, session: PaperReplaySession, order: PaperReplayOrder, snapshot) -> tuple[PaperReplaySession, PaperReplayOrder, PaperFill]:
        fill = PaperFill(
            option=snapshot.option,
            side=order.side,
            quantity=order.remaining_quantity,
            fill_price=self._fill_price(order, snapshot),
            filled_at=session.cursor_time,
        )
        updated_portfolio = apply_fill(session.portfolio, fill)
        updated_order = order.model_copy(
            update={
                "filled_quantity": order.quantity,
                "status": PaperReplayOrderStatus.FILLED,
                "updated_at": session.cursor_time,
            }
        )
        updated_session = session.model_copy(
            update={
                "portfolio": self._remark_portfolio(updated_portfolio, session.cursor_time),
                "working_orders": [candidate for candidate in session.working_orders if candidate.order_id != order.order_id],
                "recent_orders": self._append_recent_order(session, updated_order),
                "updated_at": self._now(),
            }
        )
        return updated_session, updated_order, fill

    async def _resolve_option(self, ticker: str, request: PaperReplayOrderRequest) -> Option:
        chain = await self.market_service.get_chain(ticker, profile="trading")
        option = self._find_option_in_chain(
            chain,
            expiry=request.expiry,
            strike=request.strike,
            option_type=request.option_type,
        )
        if option is None:
            raise ReplayLifecycleError(404, "Requested replay option was not found in the current chain")
        return option

    async def _snapshot_for_request(self, request: PaperReplayOrderRequest, cursor_time: datetime):
        option = await self._resolve_option(request.ticker, request)
        snapshot = self._find_snapshot(option, cursor_time)
        if snapshot is None:
            raise ReplayLifecycleError(409, "No historical option snapshot is available at the replay cursor")

        class SnapshotView:
            def __init__(self, option, point):
                self.option = option
                self.bid = point.bid
                self.ask = point.ask
                self.delta = point.delta
                self.gamma = point.gamma
                self.vega = point.vega
                self.theta = point.theta
        return SnapshotView(option, snapshot)

    async def submit_order(self, session_id: str, request: PaperReplayOrderRequest) -> PaperReplayOrderResult:
        async with self._locks[session_id]:
            session = self.get_session(session_id)
            if request.ticker != session.ticker:
                raise ReplayLifecycleError(409, "Replay sessions are scoped to one underlying ticker")
            snapshot = await self._snapshot_for_request(request, session.cursor_time)
            created_at = self._now()
            order = PaperReplayOrder(
                order_id=str(uuid4()),
                session_id=session.session_id,
                ticker=request.ticker,
                option_type=request.option_type,
                strike=request.strike,
                expiry=request.expiry,
                side=request.side,
                quantity=request.quantity,
                filled_quantity=0,
                order_type=request.order_type,
                limit_price=request.limit_price,
                status=PaperReplayOrderStatus.WORKING,
                created_at=created_at,
                updated_at=created_at,
            )
            if self._marketable(order, snapshot):
                updated_session, updated_order, fill = await self._fill_replay_order(session, order, snapshot)
                self._sessions[session_id] = updated_session
                return PaperReplayOrderResult(session=updated_session, order=updated_order, fill=fill, message="Replay order filled.")

            working_order = order.model_copy(update={"status": PaperReplayOrderStatus.WORKING})
            updated_session = session.model_copy(
                update={
                    "working_orders": [working_order, *session.working_orders],
                    "recent_orders": self._append_recent_order(session, working_order),
                    "updated_at": self._now(),
                }
            )
            self._sessions[session_id] = updated_session
            return PaperReplayOrderResult(
                session=updated_session,
                order=working_order,
                fill=None,
                message="Replay order is working at the current cursor.",
            )

    async def seek_session(self, session_id: str, request: PaperReplaySeekRequest) -> PaperReplaySession:
        async with self._locks[session_id]:
            session = self.get_session(session_id)
            if request.cursor_time < session.window_start or request.cursor_time > session.window_end:
                raise ReplayLifecycleError(409, "Replay cursor must stay inside the session window")
            updated = session.model_copy(update={"cursor_time": request.cursor_time})
            remaining_working: list[PaperReplayOrder] = []
            portfolio = updated.portfolio
            recent_orders = list(updated.recent_orders)
            for order in updated.working_orders:
                snapshot = await self._snapshot_for_request(
                    PaperReplayOrderRequest(
                        ticker=order.ticker,
                        option_type=order.option_type,
                        strike=order.strike,
                        expiry=order.expiry,
                        side=order.side,
                        quantity=order.remaining_quantity,
                        order_type=order.order_type,
                        limit_price=order.limit_price,
                    ),
                    request.cursor_time,
                )
                if self._marketable(order, snapshot):
                    fill = PaperFill(
                        option=snapshot.option,
                        side=order.side,
                        quantity=order.remaining_quantity,
                        fill_price=self._fill_price(order, snapshot),
                        filled_at=request.cursor_time,
                    )
                    portfolio = apply_fill(portfolio, fill)
                    filled_order = order.model_copy(
                        update={
                            "filled_quantity": order.quantity,
                            "status": PaperReplayOrderStatus.FILLED,
                            "updated_at": request.cursor_time,
                        }
                    )
                    recent_orders = [filled_order, *[candidate for candidate in recent_orders if candidate.order_id != order.order_id]][:25]
                else:
                    remaining_working.append(order.model_copy(update={"updated_at": request.cursor_time}))
            final_session = updated.model_copy(
                update={
                    "portfolio": self._remark_portfolio(portfolio, request.cursor_time),
                    "working_orders": remaining_working,
                    "recent_orders": recent_orders,
                    "updated_at": self._now(),
                }
            )
            self._sessions[session_id] = final_session
            return final_session
