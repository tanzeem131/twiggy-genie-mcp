import React from "react";

/** Minimal safe markdown-like renderer for Genie chat replies (bold, code, bullets). */
export const MessageText: React.FC<{ text: string }> = ({ text }) => {
  const lines = text.split("\n");

  const renderInline = (line: string, keyPrefix: string) => {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return parts.map((part, idx) => {
      if (part.startsWith("**") && part.endsWith("**")) {
        return (
          <strong key={`${keyPrefix}-${idx}`} className="font-semibold text-ink">
            {part.slice(2, -2)}
          </strong>
        );
      }
      if (part.startsWith("`") && part.endsWith("`")) {
        return (
          <code
            key={`${keyPrefix}-${idx}`}
            className="rounded bg-brand-50 px-1.5 py-0.5 font-mono text-[12px] text-brand-700"
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      return <React.Fragment key={`${keyPrefix}-${idx}`}>{part}</React.Fragment>;
    });
  };

  return (
    <div className="space-y-1.5 text-[14px] leading-relaxed text-ink">
      {lines.map((raw, i) => {
        const line = raw.trim();
        if (!line) return <div key={i} className="h-1" />;
        if (line.startsWith("- ") || line.startsWith("* ")) {
          return (
            <div key={i} className="flex items-start gap-2 pl-1">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" />
              <span>{renderInline(line.slice(2), `li-${i}`)}</span>
            </div>
          );
        }
        return <p key={i}>{renderInline(line, `p-${i}`)}</p>;
      })}
    </div>
  );
};
