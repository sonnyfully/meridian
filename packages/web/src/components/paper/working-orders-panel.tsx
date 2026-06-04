"use client";

import { useState } from "react";

import { useCancelPaperOrder, useModifyPaperOrder } from "@/hooks/usePaperOrders";
import { formatCompactNumber, formatDateTime, formatProbability } from "@/lib/format";
import type { PaperOrder, PaperOrdersResponse, PaperTimeInForce } from "@/types/api";
import { Badge, Button, Input, Panel, Select, Tabs } from "@/components/ui/primitives";

function orderLabel(order: PaperOrder): string {
  return `${order.side.toUpperCase()} ${order.option_type.toUpperCase()} ${formatProbability(order.strike, "cents")}`;
}

function statusTone(status: PaperOrder["status"]): "default" | "positive" | "negative" | "warning" {
  if (status === "filled") {
    return "positive";
  }
  if (status === "rejected") {
    return "negative";
  }
  if (status === "canceled" || status === "expired") {
    return "warning";
  }
  return "default";
}

export function WorkingOrdersPanel({
  orders,
  compact = false
}: {
  orders: PaperOrdersResponse | undefined;
  compact?: boolean;
}) {
  const modifyMutation = useModifyPaperOrder();
  const cancelMutation = useCancelPaperOrder();
  const [editingOrderId, setEditingOrderId] = useState<string | null>(null);
  const [draftLimitPrice, setDraftLimitPrice] = useState("");
  const [draftQuantity, setDraftQuantity] = useState("1");
  const [draftTimeInForce, setDraftTimeInForce] = useState<PaperTimeInForce>("gtc");
  const [draftExpiresAt, setDraftExpiresAt] = useState("");
  const parsedLimitPrice = Number(draftLimitPrice);
  const parsedQuantity = Number(draftQuantity);
  const hasValidLimitPrice =
    draftLimitPrice === "" || (Number.isFinite(parsedLimitPrice) && parsedLimitPrice >= 0 && parsedLimitPrice <= 1);
  const hasValidQuantity = Number.isFinite(parsedQuantity) && parsedQuantity >= 1;
  const hasValidExpiresAt =
    draftTimeInForce !== "gtd" || (draftExpiresAt.length > 0 && !Number.isNaN(new Date(draftExpiresAt).getTime()));

  function beginEdit(order: PaperOrder) {
    setEditingOrderId(order.order_id);
    setDraftLimitPrice(order.limit_price?.toFixed(3) ?? "");
    setDraftQuantity(String(order.quantity));
    setDraftTimeInForce(order.time_in_force);
    setDraftExpiresAt(order.expires_at ? order.expires_at.slice(0, 16) : "");
  }

  async function save(order: PaperOrder) {
    if (!hasValidLimitPrice || !hasValidQuantity || !hasValidExpiresAt) {
      return;
    }
    await modifyMutation.mutateAsync({
      orderId: order.order_id,
      request: {
        limit_price: draftLimitPrice === "" ? order.limit_price : parsedLimitPrice,
        quantity: Math.max(1, parsedQuantity || order.quantity),
        time_in_force: draftTimeInForce,
        expires_at: draftTimeInForce === "gtd" && draftExpiresAt ? new Date(draftExpiresAt).toISOString() : null
      }
    });
    setEditingOrderId(null);
  }

  async function cancel(orderId: string) {
    await cancelMutation.mutateAsync(orderId);
    if (editingOrderId === orderId) {
      setEditingOrderId(null);
    }
  }

  return (
    <Panel
      title="Working Orders"
      eyebrow={compact ? "Live Queue" : `${orders?.working_orders.length ?? 0} resting`}
      aside={
        compact ? null : (
          <Badge tone="accent">
            {(orders?.reserved_order_cash ?? 0) + (orders?.reserved_order_margin ?? 0) > 0
              ? `${formatCompactNumber((orders?.reserved_order_cash ?? 0) + (orders?.reserved_order_margin ?? 0))} held`
              : "No holds"}
          </Badge>
        )
      }
    >
      <div className="working-orders">
        {orders?.working_orders.length ? null : <div className="empty-state">No resting paper orders.</div>}
        {orders?.working_orders.map((order) => (
          <div key={order.order_id} className="working-order-card">
            <div className="working-order-card__header">
              <div>
                <div className="list-table__title">{orderLabel(order)}</div>
                <div className="list-table__meta">
                  {order.underlying_ticker} · Qty {order.remaining_quantity} · Limit{" "}
                  {order.limit_price !== null ? formatProbability(order.limit_price, "cents") : "market"}
                </div>
              </div>
              <Badge tone={statusTone(order.status)}>{order.status}</Badge>
            </div>
            <div className="working-order-card__meta">
              <span>Expires {order.expires_at ? formatDateTime(order.expires_at) : "GTC"}</span>
              <span>Updated {formatDateTime(order.updated_at)}</span>
            </div>
            {editingOrderId === order.order_id ? (
              <div className="working-order-editor">
                <div className="working-order-editor__grid">
                  <div className="ticket__field">
                    <label className="ticket__label" htmlFor={`limit-${order.order_id}`}>
                      Limit
                    </label>
                    <Input
                      id={`limit-${order.order_id}`}
                      min={0}
                      max={1}
                      step={0.001}
                      type="number"
                      value={draftLimitPrice}
                      onChange={(event) => setDraftLimitPrice(event.target.value)}
                    />
                  </div>
                  <div className="ticket__field">
                    <label className="ticket__label" htmlFor={`qty-${order.order_id}`}>
                      Quantity
                    </label>
                    <Input
                      id={`qty-${order.order_id}`}
                      min={1}
                      step={1}
                      type="number"
                      value={draftQuantity}
                      onChange={(event) => setDraftQuantity(event.target.value)}
                    />
                  </div>
                </div>
                <div className="working-order-editor__grid">
                  <div className="ticket__field">
                    <label className="ticket__label" htmlFor={`tif-${order.order_id}`}>
                      Time In Force
                    </label>
                    <Select
                      id={`tif-${order.order_id}`}
                      value={draftTimeInForce}
                      onChange={(event) => setDraftTimeInForce(event.target.value as PaperTimeInForce)}
                    >
                      <option value="gtc">GTC</option>
                      <option value="gtd">GTD</option>
                    </Select>
                  </div>
                  {draftTimeInForce === "gtd" ? (
                    <div className="ticket__field">
                      <label className="ticket__label" htmlFor={`expiry-${order.order_id}`}>
                        Expire At
                      </label>
                      <Input
                        id={`expiry-${order.order_id}`}
                        type="datetime-local"
                        value={draftExpiresAt}
                        onChange={(event) => setDraftExpiresAt(event.target.value)}
                      />
                    </div>
                  ) : null}
                </div>
                <div className="working-order-actions">
                  <Button
                    onClick={() => void save(order)}
                    disabled={modifyMutation.isPending || !hasValidLimitPrice || !hasValidQuantity || !hasValidExpiresAt}
                  >
                    {modifyMutation.isPending ? "Saving..." : "Save"}
                  </Button>
                  <Button variant="ghost" onClick={() => setEditingOrderId(null)}>
                    Close
                  </Button>
                </div>
              </div>
            ) : null}
            <div className="working-order-actions">
              <Button variant="secondary" onClick={() => beginEdit(order)}>
                Modify
              </Button>
              <Button variant="danger" onClick={() => void cancel(order.order_id)} disabled={cancelMutation.isPending}>
                {cancelMutation.isPending ? "Canceling..." : "Cancel"}
              </Button>
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

export function PaperOrdersHistory({
  orders
}: {
  orders: PaperOrdersResponse | undefined;
}) {
  const [tab, setTab] = useState<"working" | "recent">("working");

  return (
    <Panel title="Order Blotter" eyebrow="Paper Lifecycle">
      <Tabs
        value={tab}
        onChange={setTab}
        items={[
          { label: "Working", value: "working" },
          { label: "Recent", value: "recent" }
        ]}
      />
      {tab === "working" ? (
        <div className="list-table">
          {orders?.working_orders.length ? null : <div className="empty-state">No working orders right now.</div>}
          {orders?.working_orders.map((order) => (
            <div key={order.order_id} className="list-table__row list-table__row--static">
              <div>
                <div className="list-table__title">{orderLabel(order)}</div>
                <div className="list-table__meta">{order.underlying_ticker}</div>
              </div>
              <div className="list-table__meta">Qty {order.remaining_quantity}</div>
              <div className="list-table__value">{formatProbability(order.limit_price ?? 0, "cents")}</div>
            </div>
          ))}
        </div>
      ) : (
        <div className="list-table">
          {orders?.recent_orders.length ? null : <div className="empty-state">No recent order history yet.</div>}
          {orders?.recent_orders.map((order) => (
            <div key={order.order_id} className="list-table__row list-table__row--static">
              <div>
                <div className="list-table__title">{orderLabel(order)}</div>
                <div className="list-table__meta">{formatDateTime(order.updated_at)}</div>
              </div>
              <div className="list-table__meta">
                <Badge tone={statusTone(order.status)}>{order.status}</Badge>
              </div>
              <div className="list-table__value">{order.status_reason ?? formatProbability(order.limit_price ?? 0, "cents")}</div>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}
