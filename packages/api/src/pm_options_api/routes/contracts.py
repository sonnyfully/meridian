"""Contract discovery routes."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends
from fastapi import HTTPException

from pm_options.models import Contract, OptionType

from pm_options_api.deps import ApiRuntime, get_runtime
from pm_options_api.market_models import (
    BrowseContractsResponse,
    ContractHistoryResponse,
    ContractSummary,
    KalshiConnectionStatus,
    UnderlyingOrderbookSnapshot,
)
from pm_options_api.paper_store import PaperOrderRequest

router = APIRouter()


def _to_contract_summary(runtime: ApiRuntime, contract: Contract) -> ContractSummary:
    terminal_supported, terminal_reason = runtime.market_service.get_terminal_support(contract)
    return ContractSummary.from_contract(
        contract,
        terminal_supported=terminal_supported,
        terminal_reason=terminal_reason,
    )


@router.get("/contracts", response_model=list[ContractSummary])
async def list_contracts(
    series_ticker: str | None = None,
    runtime: ApiRuntime = Depends(get_runtime),
) -> list[ContractSummary]:
    if series_ticker is not None:
        return [
            _to_contract_summary(runtime, contract)
            for contract in runtime.engine.list_contracts(series_ticker)
        ]
    return [
        _to_contract_summary(runtime, contract)
        for contract in await runtime.market_service.get_tracked_contracts()
    ]


@router.get("/contracts/browse", response_model=BrowseContractsResponse)
async def browse_contracts(
    cursor: str | None = None,
    limit: int = 50,
    status: str | None = "open",
    series_ticker: str | None = None,
    event_ticker: str | None = None,
    min_close_ts: int | None = None,
    max_close_ts: int | None = None,
    tickers: str | None = None,
    include_unsupported: bool = False,
    runtime: ApiRuntime = Depends(get_runtime),
) -> BrowseContractsResponse:
    page = await runtime.market_service.browse_contracts(
        cursor=cursor,
        limit=limit,
        status=status,
        series_ticker=series_ticker,
        event_ticker=event_ticker,
        min_close_ts=min_close_ts,
        max_close_ts=max_close_ts,
        tickers=None if tickers is None else tuple(item.strip() for item in tickers.split(",") if item.strip()),
        include_unsupported=include_unsupported,
    )
    return BrowseContractsResponse(
        markets=[_to_contract_summary(runtime, contract) for contract in page.markets],
        cursor=page.cursor,
    )


@router.get("/contracts/status", response_model=KalshiConnectionStatus)
async def get_kalshi_status(
    runtime: ApiRuntime = Depends(get_runtime),
) -> KalshiConnectionStatus:
    return await runtime.market_service.get_kalshi_status()


@router.get("/contracts/{ticker}", response_model=ContractSummary)
async def get_contract(
    ticker: str,
    runtime: ApiRuntime = Depends(get_runtime),
) -> ContractSummary:
    try:
        contract = await runtime.market_service.get_contract(ticker)
        return _to_contract_summary(runtime, contract)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Contract not found") from exc
        raise
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/contracts/{ticker}/orderbook", response_model=UnderlyingOrderbookSnapshot)
async def get_contract_orderbook(
    ticker: str,
    runtime: ApiRuntime = Depends(get_runtime),
) -> UnderlyingOrderbookSnapshot:
    try:
        return await runtime.market_service.get_orderbook(ticker)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Contract orderbook not found") from exc
        raise
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/contracts/{ticker}/history", response_model=ContractHistoryResponse)
async def get_contract_history(
    ticker: str,
    range: str = "1d",
    expiry: str | None = None,
    strike: float | None = None,
    option_type: OptionType | None = None,
    runtime: ApiRuntime = Depends(get_runtime),
) -> ContractHistoryResponse:
    try:
        parsed_expiry = None
        if expiry is not None:
            parsed_expiry = PaperOrderRequest(
                underlying_ticker=ticker,
                option_type=option_type or OptionType.CALL,
                strike=strike or 0.5,
                expiry=expiry,
                side="buy",
                quantity=1,
            ).expiry
        return await runtime.market_service.get_history(
            ticker,
            range,
            expiry=parsed_expiry,
            strike=strike,
            option_type=option_type,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
