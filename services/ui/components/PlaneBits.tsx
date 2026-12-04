"use client";

import { palette, role } from "@/lib/spectrum-tokens";
import type { PlaneCounts } from "@/lib/api";

/** Plane's state groups, in board order, with the colours the console uses for them. */
export const GROUPS: { key: keyof PlaneCounts; label: string; color: string }[] = [
  { key: "backlog", label: "Backlog", color: palette.gray[400] },
  { key: "unstarted", label: "Todo", color: palette.indigo[700] },
  { key: "started", label: "In progress", color: palette.orange[800] },
  { key: "completed", label: "Done", color: role.positive },
  { key: "cancelled", label: "Cancelled", color: role.negative },
];

export const PRIORITY: Record<string, { label: string; color: string; bars: number }> = {
  urgent: { label: "Urgent", color: role.negative, bars: 4 },
  high: { label: "High", color: role["notice-visual"], bars: 3 },
  medium: { label: "Medium", color: role.accent, bars: 2 },
  low: { label: "Low", color: palette.gray[500], bars: 1 },
};

export function PriorityMark({ priority }: { priority: string | null }) {
  const p = PRIORITY[priority ?? ""] ?? null;
  if (!p) return null;
  return (
    <span className="inline-flex items-end gap-[2px]" title={`${p.label} priority`} aria-label={`${p.label} priority`}>
      {[1, 2, 3, 4].map((i) => (
        <span key={i} className="w-[3px] rounded-sm" style={{ height: 3 + i * 2.5, background: i <= p.bars ? p.color : role.border }} />
      ))}
    </span>
  );
}

/** A segmented progress bar: how many work items sit in each state group. */
export function GroupBar({ counts, height = 8 }: { counts: PlaneCounts; height?: number }) {
  const total = GROUPS.reduce((a, g) => a + (counts[g.key] || 0), 0) || 1;
  return (
    <div className="flex overflow-hidden rounded-full bg-mist" style={{ height }}>
      {GROUPS.map((g, i) => counts[g.key] ? (
        <span key={g.key} className="bar-grow h-full" title={`${g.label}: ${counts[g.key]}`}
              style={{ width: `${(100 * counts[g.key]) / total}%`, background: g.color, animationDelay: `${120 + i * 90}ms` }} />
      ) : null)}
    </div>
  );
}
