import React, { useState } from "react";
import { AlertTriangle, Check, Clock, MapPin, ShieldCheck } from "lucide-react";
import type { OrderPreview } from "../types";

interface Props {
  preview: OrderPreview;
  disabled?: boolean;
  onConfirm: (preview: OrderPreview, confirmHighValue: boolean) => Promise<void>;
  onDismiss: () => void;
}

export const OrderPreviewCard: React.FC<Props> = ({ preview, disabled, onConfirm, onDismiss }) => {
  const [stepTwo, setStepTwo] = useState(false);
  const [busy, setBusy] = useState(false);

  const handlePrimaryClick = async () => {
    if (preview.requires_high_value_confirm && !stepTwo) {
      setStepTwo(true);
      return;
    }
    setBusy(true);
    try {
      await onConfirm(preview, stepTwo);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-3 overflow-hidden rounded-2xl border border-brand-200 bg-white shadow-soft">
      <div className="flex items-center justify-between bg-brand-50 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-brand-500" />
          <span className="text-[13px] font-bold text-ink">Order Preview · {preview.restaurant_name}</span>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-brand-600 shadow-sm">
          <Clock className="h-3 w-3" />~{preview.eta_minutes} mins
        </span>
      </div>

      <div className="space-y-2.5 px-4 py-3 text-[13px]">
        <div className="space-y-1">
          {preview.items.map((item) => (
            <div key={item.dish_id} className="flex items-center justify-between text-ink">
              <span>
                <span className="font-semibold">{item.quantity}×</span> {item.name}
              </span>
              <span className="font-medium">₹{item.line_total}</span>
            </div>
          ))}
        </div>

        <div className="space-y-1 border-t border-dashed border-gray-200 pt-2 text-[12px] text-ink-muted">
          <div className="flex justify-between">
            <span>Subtotal</span>
            <span>₹{preview.subtotal_inr}</span>
          </div>
          <div className="flex justify-between">
            <span>Delivery Fee</span>
            <span>{preview.delivery_fee_inr === 0 ? "FREE" : `₹${preview.delivery_fee_inr}`}</span>
          </div>
          <div className="flex justify-between">
            <span>GST (5%)</span>
            <span>₹{preview.tax_inr}</span>
          </div>
          <div className="flex justify-between pt-1 text-[14px] font-bold text-ink">
            <span>To Pay</span>
            <span>₹{preview.total_inr}</span>
          </div>
        </div>

        <div className="flex items-center gap-1.5 rounded-lg bg-gray-50 px-2.5 py-1.5 text-[12px] text-ink-muted">
          <MapPin className="h-3.5 w-3.5 shrink-0 text-brand-500" />
          <span className="truncate">{preview.delivery_address}</span>
        </div>

        {preview.budget_warning && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <span>{preview.budget_warning}</span>
          </div>
        )}

        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            disabled={disabled || busy}
            onClick={handlePrimaryClick}
            className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl px-4 py-2.5 text-[13px] font-semibold text-white transition ${
              stepTwo
                ? "bg-amber-600 hover:bg-amber-700"
                : "bg-brand-500 hover:bg-brand-600"
            } disabled:cursor-not-allowed disabled:opacity-50`}
          >
            <Check className="h-4 w-4" />
            {busy
              ? "Placing Order..."
              : stepTwo
              ? `Yes, Confirm ₹${preview.total_inr}`
              : preview.requires_high_value_confirm
              ? "Review & Confirm High Value"
              : `Confirm & Place Order · ₹${preview.total_inr}`}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onDismiss}
            className="rounded-xl border border-gray-200 px-3.5 py-2.5 text-[13px] font-medium text-ink-muted hover:bg-gray-50 hover:text-ink"
          >
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
};
