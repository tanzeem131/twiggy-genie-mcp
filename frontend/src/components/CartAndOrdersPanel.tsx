import React from "react";
import {
  AlertTriangle,
  Bike,
  CheckCircle2,
  Minus,
  Plus,
  ShoppingBag,
  Trash2,
  XCircle,
} from "lucide-react";
import type { CartState, OrderDetail } from "../types";

const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

const STEP_LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
};

interface Props {
  cart: CartState | null;
  budget: number;
  activeOrder: OrderDetail | null;
  onUpdateQty: (dishId: string, qty: number) => void;
  onClearCart: () => void;
  onCheckoutPreview: () => void;
  onCancelOrder: (orderId: string) => void;
  busy?: boolean;
}

export const CartAndOrdersPanel: React.FC<Props> = ({
  cart,
  budget,
  activeOrder,
  onUpdateQty,
  onClearCart,
  onCheckoutPreview,
  onCancelOrder,
  busy,
}) => {
  const hasItems = Boolean(cart && cart.items.length > 0);
  const total = cart?.total_inr ?? 0;
  const pct = budget > 0 ? Math.min(100, Math.round((total / budget) * 100)) : 0;
  const overBudget = total > budget;
  const overHighValue = total > 2000;

  const currentIdx = activeOrder ? STEPS.indexOf(activeOrder.status) : -1;
  const isCancelled = activeOrder?.status === "CANCELLED";
  const canCancel = activeOrder?.status === "PLACED" || activeOrder?.status === "ACCEPTED";

  return (
    <aside className="flex h-full flex-col gap-4 overflow-y-auto border-l border-gray-200/80 bg-white p-4">
      {/* Live Cart */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-brand-50 text-brand-500">
              <ShoppingBag className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-ink">Your Cart</h2>
              {cart?.restaurant_name && (
                <p className="text-[11px] text-ink-muted">{cart.restaurant_name}</p>
              )}
            </div>
          </div>
          {hasItems && (
            <button
              type="button"
              onClick={onClearCart}
              title="Clear cart"
              className="rounded-lg p-1.5 text-ink-light hover:bg-red-50 hover:text-red-500"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {!hasItems ? (
          <div className="rounded-2xl border border-dashed border-gray-200 bg-[#FAFAFA] px-4 py-7 text-center">
            <ShoppingBag className="mx-auto mb-2 h-7 w-7 text-gray-300" />
            <p className="text-xs font-medium text-ink-muted">Your cart is empty</p>
            <p className="mt-0.5 text-[11px] text-ink-light">Ask Genie to find &amp; add dishes</p>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="space-y-2">
              {cart!.items.map((item) => (
                <div
                  key={item.dish_id}
                  className="flex items-center justify-between gap-2 rounded-xl border border-gray-100 bg-[#FAFAFA] px-3 py-2.5"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`inline-block h-2.5 w-2.5 shrink-0 rounded-[2px] border ${
                          item.veg_type === "veg"
                            ? "border-emerald-600 bg-emerald-500"
                            : "border-red-600 bg-red-500"
                        }`}
                      />
                      <span className="truncate text-[13px] font-semibold text-ink">{item.name}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-ink-muted">₹{item.unit_price} each</p>
                  </div>

                  <div className="flex items-center gap-1.5 rounded-lg border border-brand-200 bg-white px-1 py-0.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onUpdateQty(item.dish_id, item.quantity - 1)}
                      className="rounded p-0.5 text-brand-600 hover:bg-brand-50 disabled:opacity-40"
                    >
                      <Minus className="h-3.5 w-3.5" />
                    </button>
                    <span className="min-w-[18px] text-center text-xs font-bold text-brand-600">
                      {item.quantity}
                    </span>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                      className="rounded p-0.5 text-brand-600 hover:bg-brand-50 disabled:opacity-40"
                    >
                      <Plus className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {/* Budget bar */}
            <div className="rounded-xl bg-gray-50 px-3 py-2">
              <div className="mb-1 flex justify-between text-[11px] font-medium">
                <span className="text-ink-muted">Budget ₹{budget}</span>
                <span className={overBudget ? "text-amber-600 font-semibold" : "text-emerald-600"}>
                  {pct}%
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-gray-200">
                <div
                  className={`h-full rounded-full transition-all ${
                    overHighValue ? "bg-red-500" : overBudget ? "bg-amber-500" : "bg-brand-500"
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>

            {/* Bill breakdown */}
            <div className="space-y-1 text-[12px] text-ink-muted">
              <div className="flex justify-between">
                <span>Subtotal</span>
                <span>₹{cart!.subtotal_inr}</span>
              </div>
              <div className="flex justify-between">
                <span>Delivery</span>
                <span>{cart!.delivery_fee_inr === 0 ? "FREE" : `₹${cart!.delivery_fee_inr}`}</span>
              </div>
              <div className="flex justify-between">
                <span>GST (5%)</span>
                <span>₹{cart!.tax_inr}</span>
              </div>
              <div className="flex justify-between border-t border-gray-100 pt-1.5 text-sm font-bold text-ink">
                <span>Total</span>
                <span>₹{cart!.total_inr}</span>
              </div>
            </div>

            {overHighValue && (
              <div className="flex items-start gap-1.5 rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-800">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                <span>Above ₹2,000 — requires second confirmation</span>
              </div>
            )}

            <button
              type="button"
              disabled={busy}
              onClick={onCheckoutPreview}
              className="w-full rounded-xl bg-brand-500 py-2.5 text-[13px] font-bold text-white shadow-sm transition hover:bg-brand-600 disabled:opacity-50"
            >
              Preview Order · ₹{cart!.total_inr}
            </button>
          </div>
        )}
      </div>

      {/* Live Order Tracker */}
      {activeOrder && (
        <div className="border-t border-gray-100 pt-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
                {isCancelled ? <XCircle className="h-4 w-4 text-red-500" /> : <Bike className="h-4 w-4" />}
              </div>
              <div>
                <h3 className="text-xs font-bold text-ink">Order {activeOrder.order_id}</h3>
                <p className="text-[11px] text-ink-muted">{activeOrder.restaurant_name}</p>
              </div>
            </div>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                isCancelled
                  ? "bg-red-50 text-red-600"
                  : activeOrder.status === "DELIVERED"
                  ? "bg-emerald-50 text-emerald-700"
                  : "bg-brand-50 text-brand-600"
              }`}
            >
              {activeOrder.status.replace(/_/g, " ")}
            </span>
          </div>

          {!isCancelled ? (
            <div className="space-y-2 pl-1">
              {STEPS.map((step, i) => {
                const done = i <= currentIdx;
                const current = i === currentIdx;
                return (
                  <div key={step} className="flex items-center gap-2.5">
                    {done ? (
                      <CheckCircle2
                        className={`h-4 w-4 shrink-0 ${
                          current ? "text-brand-500" : "text-emerald-500"
                        }`}
                      />
                    ) : (
                      <span className="h-4 w-4 shrink-0 rounded-full border-2 border-gray-200 bg-white" />
                    )}
                    <span
                      className={`text-xs ${
                        current
                          ? "font-bold text-brand-600"
                          : done
                          ? "font-medium text-ink"
                          : "text-ink-light"
                      }`}
                    >
                      {STEP_LABELS[step]}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">
              This order was cancelled.
            </p>
          )}

          {canCancel && (
            <button
              type="button"
              onClick={() => onCancelOrder(activeOrder.order_id)}
              className="mt-3 w-full rounded-xl border border-red-200 py-1.5 text-xs font-semibold text-red-600 transition hover:bg-red-50"
            >
              Cancel Order
            </button>
          )}
        </div>
      )}
    </aside>
  );
};
