"""Paper-trading routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pm_options.models import OptionType

from pm_options_api.deps import ApiRuntime, get_runtime, require_account_id
from pm_options_api.order_service import OrderLifecycleError
from pm_options_api.paper_store import (
    CreatePaperPushSubscriptionRequest,
    CreatePaperAlertRequest,
    CreatePaperReplaySessionRequest,
    ModifyPaperOrderRequest,
    PaperAlertConfig,
    PaperAlertEventsResponse,
    PaperAlertsResponse,
    PaperBookSnapshot,
    PaperOrderRequest,
    PaperOrderResult,
    PaperOrdersResponse,
    PaperPortfolioResponse,
    PaperPushSubscription,
    PaperPushSubscriptionsResponse,
    PaperReplayOrderRequest,
    PaperReplayOrderResult,
    PaperReplaySession,
    PaperReplaySeekRequest,
    PaperRollRequest,
    PaperRollResult,
    PaperRiskResponse,
    PaperRiskWhatIfRequest,
    PaperRiskWhatIfResponse,
    UpdatePaperAlertRequest,
)
from pm_options_api.replay_service import ReplayLifecycleError

router = APIRouter()


def _raise_http_error(exc: OrderLifecycleError) -> None:
    if exc.result is not None:
        raise HTTPException(status_code=exc.status_code, detail=exc.result.model_dump(mode="json"))
    raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/paper/portfolio", response_model=PaperPortfolioResponse)
async def get_paper_portfolio(
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperPortfolioResponse:
    return await runtime.order_service.get_portfolio(account_id)


@router.get("/paper/orders", response_model=PaperOrdersResponse)
async def get_paper_orders(
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperOrdersResponse:
    return await runtime.order_service.list_orders(account_id)


@router.get("/paper/risk", response_model=PaperRiskResponse)
async def get_paper_risk(
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperRiskResponse:
    return await runtime.order_service.get_risk(account_id)


@router.post("/paper/risk/what-if", response_model=PaperRiskWhatIfResponse)
async def post_paper_risk_what_if(
    request: PaperRiskWhatIfRequest,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperRiskWhatIfResponse:
    try:
        return await runtime.order_service.get_risk_what_if(account_id, request)
    except OrderLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/paper/alerts", response_model=PaperAlertsResponse)
async def get_paper_alerts(
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperAlertsResponse:
    return await runtime.order_service.list_alerts(account_id)


@router.post("/paper/alerts", response_model=PaperAlertConfig)
async def post_paper_alert(
    request: CreatePaperAlertRequest,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperAlertConfig:
    return await runtime.order_service.create_alert(account_id, request)


@router.patch("/paper/alerts/{alert_id}", response_model=PaperAlertConfig)
async def patch_paper_alert(
    alert_id: str,
    request: UpdatePaperAlertRequest,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperAlertConfig:
    try:
        return await runtime.order_service.update_alert(account_id, alert_id, request)
    except OrderLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/paper/alerts/{alert_id}", response_model=PaperAlertConfig)
async def delete_paper_alert(
    alert_id: str,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperAlertConfig:
    try:
        return await runtime.order_service.delete_alert(account_id, alert_id)
    except OrderLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/paper/alerts/events", response_model=PaperAlertEventsResponse)
async def get_paper_alert_events(
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperAlertEventsResponse:
    return await runtime.order_service.list_alert_events(account_id)


@router.get("/paper/alerts/push-subscriptions", response_model=PaperPushSubscriptionsResponse)
async def get_paper_push_subscriptions(
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperPushSubscriptionsResponse:
    return await runtime.order_service.list_push_subscriptions(account_id)


@router.post("/paper/alerts/push-subscriptions", response_model=PaperPushSubscription)
async def post_paper_push_subscription(
    request: CreatePaperPushSubscriptionRequest,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperPushSubscription:
    return await runtime.order_service.create_push_subscription(account_id, request)


@router.delete("/paper/alerts/push-subscriptions/{subscription_id}", response_model=PaperPushSubscription)
async def delete_paper_push_subscription(
    subscription_id: str,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperPushSubscription:
    try:
        return await runtime.order_service.delete_push_subscription(account_id, subscription_id)
    except OrderLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/paper/book/{ticker}/{expiry}/{strike}/{option_type}", response_model=PaperBookSnapshot)
async def get_paper_book(
    ticker: str,
    expiry: str,
    strike: float,
    option_type: OptionType,
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperBookSnapshot:
    try:
        parsed_expiry = PaperOrderRequest(
            underlying_ticker=ticker,
            option_type=option_type,
            strike=strike,
            expiry=expiry,
            side="buy",
            quantity=1,
        ).expiry
    except Exception as exc:  # pragma: no cover - FastAPI validation handles most cases
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await runtime.order_service.get_book_snapshot(
        ticker=ticker,
        expiry=parsed_expiry,
        strike=strike,
        option_type=option_type,
    )


@router.post("/paper/orders", response_model=PaperOrderResult)
async def post_paper_order(
    order: PaperOrderRequest,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperOrderResult | JSONResponse:
    try:
        return await runtime.order_service.submit_order(account_id, order)
    except OrderLifecycleError as exc:
        if exc.result is not None:
            return JSONResponse(status_code=exc.status_code, content=exc.result.model_dump(mode="json"))
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/paper/rolls", response_model=PaperRollResult)
async def post_paper_roll(
    request: PaperRollRequest,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperRollResult:
    return await runtime.order_service.submit_roll(account_id, request)


@router.post("/paper/replay/sessions", response_model=PaperReplaySession)
async def post_paper_replay_session(
    request: CreatePaperReplaySessionRequest,
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperReplaySession:
    try:
        return await runtime.replay_service.create_session(request)
    except ReplayLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/paper/replay/sessions/{session_id}", response_model=PaperReplaySession)
async def get_paper_replay_session(
    session_id: str,
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperReplaySession:
    try:
        return runtime.replay_service.get_session(session_id)
    except ReplayLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/paper/replay/sessions/{session_id}/seek", response_model=PaperReplaySession)
async def post_paper_replay_seek(
    session_id: str,
    request: PaperReplaySeekRequest,
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperReplaySession:
    try:
        return await runtime.replay_service.seek_session(session_id, request)
    except ReplayLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/paper/replay/sessions/{session_id}/orders", response_model=PaperReplayOrderResult)
async def post_paper_replay_order(
    session_id: str,
    request: PaperReplayOrderRequest,
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperReplayOrderResult:
    try:
        return await runtime.replay_service.submit_order(session_id, request)
    except ReplayLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/paper/replay/sessions/{session_id}")
async def delete_paper_replay_session(
    session_id: str,
    runtime: ApiRuntime = Depends(get_runtime),
) -> dict[str, str]:
    try:
        await runtime.replay_service.delete_session(session_id)
    except ReplayLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return {"status": "deleted"}


@router.patch("/paper/orders/{order_id}", response_model=PaperOrderResult)
async def patch_paper_order(
    order_id: str,
    request: ModifyPaperOrderRequest,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperOrderResult | JSONResponse:
    try:
        return await runtime.order_service.modify_order(account_id, order_id, request)
    except OrderLifecycleError as exc:
        if exc.result is not None:
            return JSONResponse(status_code=exc.status_code, content=exc.result.model_dump(mode="json"))
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/paper/orders/{order_id}", response_model=PaperOrderResult)
async def delete_paper_order(
    order_id: str,
    account_id: str = Depends(require_account_id),
    runtime: ApiRuntime = Depends(get_runtime),
) -> PaperOrderResult:
    try:
        return await runtime.order_service.cancel_order(account_id, order_id)
    except OrderLifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
