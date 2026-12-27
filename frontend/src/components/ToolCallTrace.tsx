import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Loader2, ShieldAlert, Wrench } from "lucide-react";
import type { ToolTrace } from "../types";

const GUARDRAIL_CODES = new Set([
  "ALLERGEN_CONFLICT",
  "DIET_CONFLICT",
  "RESTAURANT_CLOSED",
  "HIGH_VALUE_RECONFIRM_REQUIRED",
  "INVALID_CONFIRMATION_ID",
  "EXPIRED_CONFIRMATION_ID",
  "ALREADY_USED_CONFIRMATION_ID",
  "CART_CHANGED_AFTER_PREVIEW",
  "DIFFERENT_RESTAURANT",
  "CANNOT_CANCEL_STATUS",
]);

function isGuardrailBlock(c: ToolTrace): boolean {
  return c.ok === false && Boolean(c.error_code && GUARDRAIL_CODES.has(c.error_code));
}

export const ToolCallTrace: React.FC<{ calls: ToolTrace[] }> = ({ calls }) => {
  const [expanded, setExpanded] = useState(false);
  if (!calls.length) return null;

  const blockedCount = calls.filter(isGuardrailBlock).length;
  const errorCount = calls.filter((c) => c.ok === false && !isGuardrailBlock(c)).length;

  return (
    <div className="mb-2.5 rounded-xl border border-orange-100 bg-brand-50/60">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between px-3 py-1.5 text-left text-[12px] font-medium text-ink-muted hover:text-ink"
      >
        <span className="flex items-center gap-1.5">
          <Wrench className="h-3.5 w-3.5 text-brand-500" />
          <span>
            {calls.length} MCP tool call{calls.length > 1 ? "s" : ""}
          </span>
          {blockedCount > 0 && (
            <span className="ml-1 inline-flex items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-semibold text-red-600">
              <ShieldAlert className="h-3 w-3" />
              {blockedCount} blocked
            </span>
          )}
          {errorCount > 0 && (
            <span className="ml-1 inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-700">
              <AlertTriangle className="h-3 w-3" />
              {errorCount} error{errorCount > 1 ? "s" : ""}
            </span>
          )}
        </span>
        {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
      </button>

      {expanded && (
        <div className="space-y-1.5 border-t border-orange-100 px-3 py-2">
          {calls.map((c, idx) => {
            const blocked = isGuardrailBlock(c);
            const errored = c.ok === false && !blocked;
            return (
              <div
                key={`${c.name}-${idx}`}
                className="rounded-lg border border-gray-100 bg-white px-2.5 py-2 text-[12px]"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 font-mono font-semibold text-ink">
                    {c.pending ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-500" />
                    ) : blocked ? (
                      <ShieldAlert className="h-3.5 w-3.5 text-red-500" />
                    ) : errored ? (
                      <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
                    ) : (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                    )}
                    <span>{c.name}</span>
                    {c.error_code && (
                      <span
                        className={`rounded px-1.5 py-0.5 font-sans text-[10px] font-semibold ${
                          blocked
                            ? "bg-red-50 text-red-600"
                            : "bg-amber-50 text-amber-700"
                        }`}
                      >
                        {c.error_code}
                      </span>
                    )}
                  </div>
                  {typeof c.latency_ms === "number" && (
                    <span className="text-[11px] text-ink-light">{c.latency_ms} ms</span>
                  )}
                </div>
                {Object.keys(c.args || {}).length > 0 && (
                  <div className="mt-1 truncate font-mono text-[11px] text-ink-muted">
                    args: {JSON.stringify(c.args)}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
