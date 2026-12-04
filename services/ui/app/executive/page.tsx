"use client";

import { palette, role } from "@/lib/spectrum-tokens";
import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  api, type BoardApplication, type BoardDepartment, type BoardEvent, type BoardRun, type BoardTile,
  type ExecutiveBoard, type StoryCounts, type Tone,
} from "@/lib/api";
import { ago, clock } from "@/lib/progress";
import { usePortfolio, type LiveState, type Moved } from "@/lib/usePortfolio";
import { useNow } from "@/lib/useNow";
import AgentAvatar from "@/components/AgentAvatar";
import Icon from "@/components/Icon";
import { Sparkline } from "@/components/charts";

/**
 * The board for the people who answer for a department: what Poiesis is building for it, what
 * waits for their decision, what is running and how delivery is going. It keeps itself up to
 * date (lib/usePortfolio.ts); nobody reloads it.
 */

const TONE: Record<Tone, { text: string; soft: string; dot: string; hex: string }> = {
  good: { text: "text-moss", soft: "bg-moss/10 text-moss", dot: "bg-moss", hex: role.positive },
  notice: { text: "text-ochre", soft: "bg-ochre/10 text-ochre", dot: "bg-ochre", hex: role.notice },
  bad: { text: "text-rust", soft: "bg-rust/10 text-rust", dot: "bg-rust", hex: role.negative },
  info: { text: "text-signal", soft: "bg-signal/10 text-signal", dot: "bg-signal", hex: role.accent },
};
const STATUS: Record<string, { label: string; pill: string; bar: string }> = {
  running: { label: "building", pill: "bg-signal/10 text-signal", bar: "bg-signal" },
  scheduled: { label: "next in line", pill: "bg-signal/10 text-signal", bar: "bg-signal/50" },
  waiting: { label: "needs a decision", pill: "bg-ochre/10 text-ochre", bar: "bg-ochre" },
  held: { label: "held", pill: "bg-ochre/10 text-ochre", bar: "bg-ochre/60" },
  queued: { label: "not started", pill: "bg-mist text-graphite", bar: "bg-rule" },
};
const APP: Record<string, { label: string; pill: string }> = {
  running: { label: "running", pill: "bg-moss/10 text-moss" },
  starting: { label: "starting", pill: "bg-signal/10 text-signal" },
  failed: { label: "failed", pill: "bg-rust/10 text-rust" },
  down: { label: "not running", pill: "bg-ochre/10 text-ochre" },
  stopped: { label: "stopped", pill: "bg-mist text-graphite" },
};
const TILE_ICON: Record<string, string> = {
  in_flight: "build", decisions: "decide", released: "release", live: "deploy", quality: "review", lead_time: "clock", effort: "spark",
};
const LIVE: Record<LiveState, { label: string; dot: string }> = {
  connecting: { label: "Connecting", dot: "live-dot live-dot-ochre" },
  live: { label: "Live", dot: "live-dot" },
  reconnecting: { label: "Reconnecting · asking every few seconds", dot: "live-dot live-dot-ochre" },
  paused: { label: "Paused", dot: "live-dot live-dot-moss !bg-graphite" },
};
const PERIODS = [7, 30, 90];
const FEW = 5;
const NEW_FOR = 9000;        // how long a line that has just been said is marked as new

function figure(value: number | null, unit: BoardTile["unit"]): string {
  if (value === null || value === undefined) return "—";
  if (unit === "score") return value.toFixed(1);
  if (unit === "hours") return value >= 48 ? `${(value / 24).toFixed(1)} d` : `${value.toFixed(value >= 10 ? 0 : 1)} h`;
  return Math.round(value).toLocaleString();
}

function signed(by: number, unit: BoardTile["unit"]): string {
  const n = unit === "count" ? String(Math.abs(Math.round(by))) : Math.abs(by).toFixed(1);
  return `${by > 0 ? "+" : "−"}${n}`;
}

/** A number that moves to its new value instead of jumping to it. */
function Moving({ value, unit }: { value: number | null; unit: BoardTile["unit"] }) {
  const [n, setN] = useState<number | null>(value);
  const from = useRef<number | null>(value);
  useEffect(() => {
    if (value === null || from.current === null || from.current === value
        || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      from.current = value;
      setN(value);
      return;
    }
    let raf = 0;
    const start = from.current, t0 = performance.now();
    const step = (t: number) => {
      const p = Math.min(1, (t - t0) / 700);
      setN(start + (value - start) * (1 - Math.pow(1 - p, 3)));
      if (p < 1) raf = requestAnimationFrame(step); else from.current = value;
    };
    raf = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(raf); from.current = value; };
  }, [value]);
  return <>{figure(n, unit)}</>;
}

function Tile({ tile, moved, now, delay }: { tile: BoardTile; moved?: Moved; now: number; delay: number }) {
  const tone = TONE[tile.tone] ?? TONE.info;
  const fresh = moved && now - moved.at < 60000;
  return (
    <div data-tile={tile.key} data-value={tile.value ?? ""}
         className={`enter relative overflow-hidden rounded-xl border bg-paper p-4 shadow-spectrum transition-colors duration-700 ${fresh ? "exec-moved border-signal/50" : "border-rule"}`}
         style={{ animationDelay: `${delay}ms` }}>
      <div className="flex items-center gap-2 text-[12px] text-graphite">
        <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md" style={{ background: `${tone.hex}14`, color: tone.hex }}>
          <Icon name={TILE_ICON[tile.key] ?? "dot"} size={13} />
        </span>
        <span className="truncate">{tile.label}</span>
      </div>
      <p className="mt-2 flex items-baseline gap-2 text-[28px] font-semibold leading-none tracking-[-0.02em] tabular-nums">
        <span className="exec-figure"><Moving value={tile.value} unit={tile.unit} /></span>
        {tile.unit === "score" && tile.value !== null && <span className="text-[13px] font-normal text-graphite">of 100</span>}
        {tile.change ? (
          <span className={`rounded-full px-1.5 py-0.5 text-[11px] font-medium ${tile.change > 0 ? "bg-moss/10 text-moss" : "bg-rust/10 text-rust"}`}>
            {signed(tile.change, tile.unit)}
          </span>
        ) : null}
      </p>
      <p className="mt-1.5 text-[12px] leading-snug text-graphite">{tile.hint}</p>
      {fresh && moved ? (
        <p className="exec-moved-note mt-1 text-[11.5px] font-medium text-signal" role="status">
          {signed(moved.by, tile.unit)} at {clock(new Date(moved.at).toISOString())}
        </p>
      ) : null}
      {tile.spark && tile.spark.some((v) => v > 0) && (
        <div className="mt-3 -mb-1"><Sparkline values={tile.spark} color={tone.hex} height={28} /></div>
      )}
    </div>
  );
}

function Card({ title, right, children, className = "", id }: {
  title: string; right?: React.ReactNode; children: React.ReactNode; className?: string; id?: string;
}) {
  return (
    <section id={id} className={`enter flex min-w-0 flex-col overflow-hidden rounded-xl border border-rule bg-paper shadow-spectrum ${className}`}>
      <header className="flex items-center gap-2 border-b border-rule px-4 py-3">
        <h2 className="text-[14px] font-semibold">{title}</h2>
        <div className="ml-auto flex items-center gap-2 text-[11.5px] text-graphite">{right}</div>
      </header>
      <div className="min-w-0 flex-1">{children}</div>
    </section>
  );
}

function Nothing({ icon = "check", children }: { icon?: string; children: React.ReactNode }) {
  return (
    <div className="grid place-items-center px-4 py-9 text-center">
      <span className="grid h-10 w-10 place-items-center rounded-full bg-moss/10 text-moss"><Icon name={icon} size={18} /></span>
      <p className="mt-2 max-w-[44ch] text-[13px] text-graphite">{children}</p>
    </div>
  );
}

function More({ all, total, toggle }: { all: boolean; total: number; toggle: () => void }) {
  if (total <= FEW) return null;
  return (
    <button type="button" onClick={toggle} className="w-full border-t border-rule px-4 py-2 text-left text-[12.5px] font-medium text-signal hover:bg-mist">
      {all ? "Show the first five" : `Show all ${total}`}
    </button>
  );
}

function stories(s: StoryCounts | null | undefined): string {
  if (!s) return "";
  const planned = s.planned ?? s.built ?? 0;
  if (!planned) return "";
  if (s.built === undefined) return `${planned} ${planned === 1 ? "story" : "stories"} planned`;
  return `${s.built} of ${Math.max(planned, s.built)} built · ${s.green ?? 0} passing`;
}

/** Whose idea it is, and the way to say it is somebody else's. */
function Department({ value, all, onChange }: { value: string | null; all: BoardDepartment[]; onChange: (key: string) => void }) {
  const known = all.filter((d) => d.key !== "all");
  const title = known.find((d) => d.key === value)?.title ?? "Not assigned";
  return (
    <span className="relative inline-flex shrink-0 items-center rounded-full bg-mist px-2 py-[1px] text-[10.5px] font-medium text-slate hover:bg-rule/60" title="Move to another department">
      {title}
      <select aria-label={`Department: ${title}. Move to another`} value={value ?? "other"} onChange={(e) => onChange(e.target.value)}
              className="absolute inset-0 h-full w-full cursor-pointer opacity-0">
        {known.map((d) => <option key={d.key} value={d.key}>{d.title}</option>)}
      </select>
    </span>
  );
}

function Stream({ board }: { board: ExecutiveBoard }) {
  const busiest = Math.max(1, ...board.stream.map((s) => s.runs.length));
  return (
    <div className="overflow-x-auto px-4 pb-4 pt-5">
      <ol className="flex min-w-[820px] items-start">
        {board.stream.map((s, i) => {
          const n = s.runs.length;
          const waiting = s.runs.some((r) => r.status === "waiting" || r.status === "held");
          const working = s.runs.some((r) => r.status === "running");
          const tone = working ? "border-signal bg-signal text-white" : waiting ? "border-ochre bg-ochre text-white" : n ? "border-graphite bg-graphite text-white" : "border-rule bg-paper text-graphite";
          return (
            <li key={s.key} data-stage={s.key} data-count={n} className="relative flex min-w-0 flex-1 flex-col items-center text-center">
              {i > 0 && <span aria-hidden className="absolute right-1/2 top-[17px] -z-0 h-px w-full bg-rule" />}
              <span className={`relative z-10 grid h-9 w-9 place-items-center rounded-full border ${tone} ${working ? "agent-live" : ""}`}
                    style={{ ["--agent-glow" as any]: "#0265DC55" }}>
                {n ? <b className="text-[13px] tabular-nums">{n}</b> : <Icon name={s.key} size={15} />}
              </span>
              <span className={`mt-1.5 text-[11.5px] ${n ? "font-semibold text-ink" : "text-graphite"}`}>{s.label}</span>
              <span aria-hidden className="mt-1 h-1 w-[70%] overflow-hidden rounded-full bg-mist">
                <span className={`block h-full rounded-full ${working ? "bg-signal" : waiting ? "bg-ochre" : "bg-graphite"}`} style={{ width: `${(n / busiest) * 100}%` }} />
              </span>
              <span className="mt-1.5 flex w-full flex-col items-center gap-1 px-0.5">
                {s.runs.slice(0, 3).map((r) => (
                  <Link key={r.id} href={`/runs/${r.id}`} title={`${r.title} · ${STATUS[r.status]?.label ?? r.status}`}
                        className={`max-w-full truncate rounded-full px-1.5 py-[1px] text-[10.5px] font-medium hover:underline ${STATUS[r.status]?.pill ?? "bg-mist text-graphite"}`}>
                    {r.title}
                  </Link>
                ))}
                {n > 3 && <span className="text-[10.5px] text-graphite">and {n - 3} more</span>}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Delivery({ board }: { board: ExecutiveBoard }) {
  const d = board.delivery;
  const most = Math.max(1, ...d.weeks.map((w) => Math.max(w.started, w.released)));
  const every = Math.ceil(d.weeks.length / 7);
  const scored = d.weeks.map((w, i) => ({ i, score: w.score })).filter((w): w is { i: number; score: number } => w.score !== null);
  const step = 100 / d.weeks.length;
  const line = scored.map((w, k) => `${k ? "L" : "M"}${(w.i + 0.5) * step},${100 - w.score}`).join(" ");
  if (!d.weeks.some((w) => w.started || w.released)) return <Nothing icon="trend">Nothing was started or released in these {board.days} days.</Nothing>;
  return (
    <div className="px-4 pb-3 pt-4">
      <div className="relative h-[170px]">
        {[0.25, 0.5, 0.75].map((g) => <div key={g} className="absolute inset-x-0 border-t border-dashed border-rule/70" style={{ bottom: `${g * 100}%` }} />)}
        {d.threshold !== null && scored.length > 0 && (
          <div className="absolute inset-x-0 border-t border-ochre/60" style={{ bottom: `${d.threshold}%` }}>
            <span className="absolute right-0 -top-[15px] bg-paper/80 px-1 text-[10px] text-ochre">releases at {d.threshold}</span>
          </div>
        )}
        <div className="absolute inset-0 flex items-end">
          {d.weeks.map((w, i) => (
            <div key={i} className="flex h-full flex-1 items-end justify-center gap-[3px]"
                 title={`${w.label}: ${w.started} started, ${w.released} released${w.score !== null ? `, ${w.score} of 100` : ""}`}>
              <div className="col-grow w-[28%] max-w-[22px] rounded-t-[3px] bg-signal/35" style={{ height: `${(w.started / most) * 100}%`, animationDelay: `${i * 30}ms` }} />
              <div className="col-grow w-[28%] max-w-[22px] rounded-t-[3px] bg-moss" style={{ height: `${(w.released / most) * 100}%`, animationDelay: `${i * 30 + 60}ms` }} />
            </div>
          ))}
        </div>
        {scored.length > 1 && (
          <svg className="chart-fade pointer-events-none absolute inset-0 h-full w-full overflow-visible" viewBox="0 0 100 100" preserveAspectRatio="none">
            <path d={line} fill="none" stroke={palette.orange[800]} strokeWidth={2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          </svg>
        )}
        {scored.map((w) => (
          <span key={w.i} title={`${d.weeks[w.i].label}: ${w.score} of 100`}
                className="absolute h-2 w-2 -translate-x-1/2 translate-y-1/2 rounded-full border-2 border-paper bg-s2-orange-800"
                style={{ left: `${(w.i + 0.5) * step}%`, bottom: `${w.score}%` }} />
        ))}
      </div>
      <div className="mt-1.5 flex text-[10.5px] text-graphite">
        {d.weeks.map((w, i) => <span key={i} className="flex-1 text-center">{i % every ? "" : w.label}</span>)}
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-2 border-t border-rule pt-3 text-center sm:grid-cols-4">
        {[["started", String(d.started)], ["released", String(d.released)],
          ["stopped on an error", String(d.failed)], ["brief to release", figure(d.lead_time_hours, "hours")]].map(([label, value]) => (
          <div key={label} className="rounded-lg bg-mist py-1.5">
            <dd className="text-[15px] font-semibold leading-none tabular-nums">{value}</dd>
            <dt className="mt-1 text-[10.5px] text-graphite">{label}</dt>
          </div>
        ))}
      </dl>
    </div>
  );
}

function FeedLine({ e, fresh, now, showRun }: { e: BoardEvent; fresh: boolean; now: number; showRun: boolean }) {
  const tone = TONE[e.tone] ?? TONE.info;
  return (
    <li data-event={e.id} data-kind={e.kind} data-at={e.at} className={`exec-feed-line ${fresh ? "exec-new" : ""}`}>
      <Link href={`/runs/${e.run_id}`} className="flex items-start gap-2.5 px-4 py-2.5 hover:bg-mist">
        <span className="mt-[3px] w-[44px] shrink-0 font-mono text-[11px] text-graphite" title={new Date(e.at).toLocaleString()}>
          {now - Date.parse(e.at) < 86400000 ? clock(e.at).slice(0, 5) : new Date(e.at).toLocaleDateString([], { day: "2-digit", month: "short" })}
        </span>
        <AgentAvatar agentKey={e.agent} size={22} />
        <span className="min-w-0 flex-1">
          {showRun && <span className="block truncate text-[12.5px] font-semibold">{e.title}</span>}
          <span className="block text-[12.5px] leading-snug text-slate [overflow-wrap:anywhere]">{e.headline}</span>
        </span>
        <span className={`mt-[6px] h-2 w-2 shrink-0 rounded-full ${tone.dot}`} aria-hidden />
      </Link>
    </li>
  );
}

export default function ExecutivePage() {
  const [department, setDepartment] = useState("all");
  const [days, setDays] = useState(30);
  const [paused, setPaused] = useState(false);
  const [ready, setReady] = useState(false);
  const [wall, setWall] = useState(false);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const now = useNow(1000);

  // The address says which department and period, so a board can be bookmarked or put on a wall.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const d = Number(q.get("days"));
    if (q.get("department")) setDepartment(q.get("department")!);
    if (PERIODS.includes(d)) setDays(d);
    setReady(true);
    const onFull = () => setWall(document.fullscreenElement !== null);
    document.addEventListener("fullscreenchange", onFull);
    return () => document.removeEventListener("fullscreenchange", onFull);
  }, []);
  useEffect(() => {
    if (!ready) return;
    const q = new URLSearchParams();
    if (department !== "all") q.set("department", department);
    if (days !== 30) q.set("days", String(days));
    window.history.replaceState(null, "", `${window.location.pathname}${q.size ? `?${q}` : ""}`);
  }, [department, days, ready]);

  const { board, state, error, lines, arrived, moved, since, loadedAt, missed, refresh } = usePortfolio(department, days, paused || !ready);

  const feed = useMemo(() => {
    const seen = new Set<string>();
    return [...arrived, ...(board?.feed ?? [])]
      .filter((e) => { const k = `${e.run_id}:${e.headline}`; if (seen.has(e.id) || seen.has(k)) return false; seen.add(e.id); seen.add(k); return true; })
      .sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, 30);
  }, [arrived, board]);
  // New is what was said a moment ago and reached this board a moment ago; an older line that comes back into view is not.
  const isNew = (e: BoardEvent) => since[e.id] !== undefined && now - since[e.id] < NEW_FOR && now - Date.parse(e.at) < 120000;
  const news = feed.filter(isNew).length;

  const move = async (runId: string, to: string) => {
    try {
      await api.setDepartment(runId, to);
      setFailure(null);
      await refresh();
    } catch (e: any) {
      setFailure(e?.message ?? "That did not work. Try again.");
    }
  };
  const toWall = () => {
    const el = root.current;
    if (!el) return;
    if (document.fullscreenElement) void document.exitFullscreen();
    else if (el.requestFullscreen) el.requestFullscreen().catch(() => setWall((w) => !w));
    else setWall((w) => !w);
  };
  const toggle = (key: string) => setOpen((o) => ({ ...o, [key]: !o[key] }));
  const some = <T,>(key: string, list: T[], few = FEW) => (open[key] ? list : list.slice(0, few));

  const everyone = department === "all";
  const title = board ? (everyone ? "Every department" : board.title) : "";
  const live = LIVE[state];
  const chosen = board?.departments.find((d) => d.key === department);

  return (
    <div ref={root} data-state={state} data-department={department}
         className={`exec-board space-y-5 ${wall ? "exec-wall" : ""}`}>
      <div className="enter flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[28px] font-semibold tracking-[-0.02em]">{title ? `${title}, right now` : "Right now"}</h1>
          <p className="mt-2 max-w-[72ch] text-[15px] leading-relaxed text-graphite">
            What Poiesis is building{everyone ? "" : ` for ${title}`}, what waits for a decision, and what is running.
            It keeps itself up to date: every figure is read from the runs themselves as they change.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="exec-state inline-flex items-center gap-2 text-[12px] text-graphite" role="status" data-state={state}>
            <span className={live.dot} /> <b className="font-medium text-ink">{live.label}</b>
            {paused && missed ? <span>· {missed} since</span> : loadedAt ? <span className="font-mono text-[11px]">· {clock(new Date(loadedAt).toISOString())}</span> : null}
          </span>
          <div className="flex rounded-full border border-rule bg-mist p-0.5 text-[12.5px]" role="group" aria-label="Period">
            {PERIODS.map((p) => (
              <button key={p} type="button" onClick={() => setDays(p)} aria-pressed={days === p}
                      className={`rounded-full px-3 py-1 transition ${days === p ? "bg-paper font-medium text-ink shadow-spectrum" : "text-graphite hover:text-ink"}`}>
                {p} days
              </button>
            ))}
          </div>
          <button type="button" onClick={() => setPaused((p) => !p)} aria-pressed={paused} aria-label={paused ? "Resume the updates" : "Pause the updates"}
                  title={paused ? "Resume the updates" : "Pause the updates"}
                  className={`grid h-8 w-8 place-items-center rounded-full border ${paused ? "border-signal bg-signal/10 text-signal" : "border-rule bg-paper text-graphite hover:bg-mist hover:text-ink"}`}>
            <Icon name={paused ? "play" : "pause"} size={14} />
          </button>
          <button type="button" onClick={() => void refresh()} aria-label="Read it again now" title="Read it again now"
                  className="grid h-8 w-8 place-items-center rounded-full border border-rule bg-paper text-graphite hover:bg-mist hover:text-ink">
            <Icon name="refresh" size={14} />
          </button>
          <button type="button" onClick={toWall} aria-pressed={wall} aria-label="Show on a wall screen" title="Show on a wall screen"
                  className={`grid h-8 w-8 place-items-center rounded-full border ${wall ? "border-signal bg-signal/10 text-signal" : "border-rule bg-paper text-graphite hover:bg-mist hover:text-ink"}`}>
            <Icon name="monitor" size={14} />
          </button>
        </div>
      </div>

      {board && (
        <nav className="enter flex flex-wrap gap-1.5" aria-label="Department">
          {board.departments.map((d) => (
            <button key={d.key} type="button" onClick={() => setDepartment(d.key)} aria-pressed={department === d.key} data-department={d.key}
                    className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-[13px] transition ${department === d.key
                      ? "border-signal bg-signal text-white" : "border-rule bg-paper text-slate hover:border-signal/50 hover:text-signal"}`}>
              <span className="font-medium">{d.key === "all" ? "Every department" : d.title}</span>
              <span className={`font-mono text-[11px] ${department === d.key ? "text-white/80" : "text-graphite"}`}>{d.ideas}</span>
              {d.waiting > 0 && <span className={`h-1.5 w-1.5 rounded-full ${department === d.key ? "bg-white" : "bg-ochre"}`} title={`${d.waiting} waiting for a decision`} />}
            </button>
          ))}
        </nav>
      )}

      {(error || failure) && <p className="text-[13px] text-rust" role="alert">{failure ?? error}</p>}

      {!board && !error && (
        <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4 xl:grid-cols-7">{[0, 1, 2, 3, 4, 5, 6].map((i) => <div key={i} className="skeleton h-[132px] rounded-xl" />)}</div>
      )}

      {board && (
        <>
          <section className="exec-tiles grid gap-3 sm:grid-cols-2 md:grid-cols-4 xl:grid-cols-7" aria-label="The figures">
            {board.tiles.map((t, i) => <Tile key={t.key} tile={t} moved={moved[t.key]} now={now} delay={40 + i * 40} />)}
          </section>

          {chosen?.library && !everyone && (
            <p className="enter -mt-1 text-[12.5px] text-graphite">
              {title} has a library of its own: what its applications share is written once and handed to each run.{" "}
              <Link href="/enterprise" className="font-medium text-signal hover:underline">See what it brings</Link>
            </p>
          )}

          <Card title="On the value stream" id="stream"
                right={<><span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-signal" />building</span>
                  <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-ochre" />waiting for someone</span></>}>
            {board.in_flight.length ? <Stream board={board} /> : <Nothing>Nothing is in flight. A brief given to Poiesis appears here at Intake and moves to the right as it is built.</Nothing>}
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Waiting for a decision" id="decisions"
                  right={board.decisions.length ? <span className="rounded-full bg-ochre/10 px-2 py-0.5 font-medium text-ochre">{board.decisions.length}</span> : null}>
              {board.decisions.length ? (
                <>
                  <ul className="divide-y divide-rule">
                    {some("decisions", board.decisions, 4).map((d) => (
                      <li key={d.run_id} data-decision={d.run_id} className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <Link href={`/runs/${d.run_id}`} className="min-w-0 truncate text-[13.5px] font-semibold hover:text-signal">{d.title}</Link>
                          <span className="shrink-0 rounded-full bg-mist px-2 py-[1px] text-[10.5px] font-medium text-slate">{d.about}</span>
                          <span className={`ml-auto shrink-0 rounded-full px-2 py-[1px] text-[11px] font-medium ${TONE[d.tone].soft}`} title={new Date(d.opened_at).toLocaleString()}>
                            {d.waited}
                          </span>
                        </div>
                        <p className="exec-clamp mt-1 text-[12.5px] leading-snug text-graphite">{d.question}</p>
                        <div className="mt-2 flex items-center gap-2">
                          <Link href={`/runs/${d.run_id}`} className="rounded bg-signal px-3 py-1 text-[12px] font-medium text-white hover:bg-signal-hover">Decide</Link>
                          {d.url && d.kind === "approve_release" && (
                            <a href={d.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded border border-rule bg-paper px-3 py-1 text-[12px] font-medium hover:bg-mist">
                              Try it <Icon name="external" size={11} />
                            </a>
                          )}
                          {d.score !== null && <span className="ml-auto font-mono text-[11.5px] text-graphite">{d.score.toFixed(1)} of 100</span>}
                        </div>
                      </li>
                    ))}
                  </ul>
                  {board.decisions.length > 4 && (
                    <button type="button" onClick={() => toggle("decisions")} className="w-full border-t border-rule px-4 py-2 text-left text-[12.5px] font-medium text-signal hover:bg-mist">
                      {open.decisions ? "Show the oldest four" : `Show all ${board.decisions.length}`}
                    </button>
                  )}
                </>
              ) : <Nothing>Nothing waits for anyone. A run stops here when it needs a person: to answer a question, to approve, to release.</Nothing>}
            </Card>
            <Card title="In flight" id="flight"
                  right={<span>{board.engine.active.length ? `${board.engine.active.length} on the models now` : "the models are idle"}{board.engine.queued.length ? ` · ${board.engine.queued.length} in line` : ""}</span>}>
              {board.in_flight.length ? (
                <>
                  <ul className="divide-y divide-rule">
                    {some("flight", board.in_flight).map((r: BoardRun) => {
                      const st = STATUS[r.status] ?? STATUS.queued;
                      const line = lines[r.id] && (!r.line || Date.parse(lines[r.id].at) >= Date.parse(r.line.at)) ? lines[r.id] : r.line;
                      const working = r.status === "running";
                      return (
                        <li key={r.id} data-run={r.id} data-status={r.status} className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <Link href={`/runs/${r.id}`} className="min-w-0 truncate text-[13.5px] font-semibold hover:text-signal">{r.title}</Link>
                            <Department value={r.department} all={board.departments} onChange={(to) => void move(r.id, to)} />
                            <span className={`ml-auto shrink-0 rounded-full px-2 py-[1px] text-[10.5px] font-medium ${st.pill}`}>{st.label}</span>
                          </div>
                          <div className="mt-2 flex items-center gap-2">
                            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-mist">
                              <div className={`h-full rounded-full transition-[width] duration-700 ${st.bar} ${working ? "flow" : ""}`} style={{ width: `${r.percent}%` }} />
                            </div>
                            <span className="w-[86px] shrink-0 text-right text-[11.5px] font-medium">{r.stage_label}</span>
                          </div>
                          <div className="mt-1.5 flex items-start gap-2 text-[12px] text-graphite">
                            {line ? (
                              <>
                                <AgentAvatar agentKey={line.agent} size={18} live={working} />
                                <span className={`exec-line min-w-0 flex-1 truncate ${line.level === "error" ? "text-rust" : ""}`} title={line.message}>{line.message}</span>
                                <span className="shrink-0 font-mono text-[11px]">{ago(line.at, now)}</span>
                              </>
                            ) : <span>started {ago(r.since, now)}</span>}
                          </div>
                          {stories(r.stories) && <p className="mt-1 font-mono text-[11px] text-graphite">{stories(r.stories)}</p>}
                        </li>
                      );
                    })}
                  </ul>
                  <More all={!!open.flight} total={board.in_flight.length} toggle={() => toggle("flight")} />
                </>
              ) : <Nothing>Nothing is being built{everyone ? "" : ` for ${title}`} at the moment.</Nothing>}
            </Card>
          </div>

          {everyone && board.departments.length > 2 && (
            <Card title="By department" id="departments">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-[13px]">
                  <thead>
                    <tr className="border-b border-rule bg-mist text-left text-[12px] text-graphite">
                      <th className="px-4 py-2 font-medium">Department</th>
                      {["Ideas", "In flight", "Waiting for a decision", `Released in ${board.days} days`, "Running"].map((h) => <th key={h} className="px-4 py-2 text-right font-medium">{h}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {board.departments.filter((d) => d.key !== "all").map((d) => (
                      <tr key={d.key} className="border-b border-rule/70 last:border-b-0 hover:bg-mist">
                        <td className="px-4 py-2.5">
                          <button type="button" onClick={() => setDepartment(d.key)} className="font-medium hover:text-signal">{d.title}</button>
                          {d.library && <span className="ml-2 rounded-full bg-signal/10 px-2 py-[1px] text-[10.5px] font-medium text-signal">has a library</span>}
                        </td>
                        <td className="px-4 py-2.5 text-right tabular-nums">{d.ideas}</td>
                        <td className="px-4 py-2.5 text-right tabular-nums">{d.in_flight || <span className="text-graphite">—</span>}</td>
                        <td className={`px-4 py-2.5 text-right tabular-nums ${d.waiting ? "font-semibold text-ochre" : "text-graphite"}`}>{d.waiting || "—"}</td>
                        <td className="px-4 py-2.5 text-right tabular-nums">{d.released || <span className="text-graphite">—</span>}</td>
                        <td className={`px-4 py-2.5 text-right tabular-nums ${d.live ? "font-semibold text-moss" : "text-graphite"}`}>{d.live || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Happening now" id="feed"
                  right={news ? <span className="rounded-full bg-signal/10 px-2 py-0.5 font-medium text-signal">{news} new</span> : <span>as it is said</span>}>
              {feed.length ? (
                <ul className="exec-feed max-h-[420px] divide-y divide-rule overflow-y-auto tape">
                  {feed.map((e) => <FeedLine key={e.id} e={e} fresh={isNew(e)} now={now} showRun />)}
                </ul>
              ) : <Nothing icon="clock">Nothing has happened in these {board.days} days. What the agents do, and what people decide, is told here as it happens.</Nothing>}
            </Card>
            <Card title="Needs attention" id="attention"
                  right={board.attention.length ? <span className="rounded-full bg-rust/10 px-2 py-0.5 font-medium text-rust">{board.attention.length}</span> : null}>
              {board.attention.length ? (
                <>
                  <ul className="divide-y divide-rule">
                    {some("attention", board.attention).map((a) => (
                      <li key={a.key} data-attention={a.key}>
                        <Link href={`/runs/${a.run_id}`} className="flex items-start gap-2.5 px-4 py-2.5 hover:bg-mist">
                          <span className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full ${TONE[a.tone].soft}`}><Icon name="alert" size={13} /></span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-[13px] font-semibold">{a.title}</span>
                            <span className="block text-[12.5px] leading-snug text-slate">{a.what}</span>
                            {a.detail && <span className="block text-[11.5px] leading-snug text-graphite">{a.detail}</span>}
                          </span>
                          <span className="shrink-0 text-[11px] text-graphite">{ago(a.at, now)}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                  <More all={!!open.attention} total={board.attention.length} toggle={() => toggle("attention")} />
                </>
              ) : <Nothing>Nothing needs anyone. A run that stops on an error, one that goes quiet, or a released application that is not running is named here.</Nothing>}
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,3fr)]">
            <Card title="Delivery" id="delivery"
                  right={<><span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-signal/35" />started</span>
                    <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-moss" />released</span>
                    <span className="inline-flex items-center gap-1"><span className="h-0.5 w-3 rounded bg-s2-orange-800" />quality</span></>}>
              <Delivery board={board} />
            </Card>

            <Card title="Where the model time went" id="effort"
                  right={<span>{board.effort.billed ? `${board.effort.profile} profile` : "local models · no token bill"}</span>}>
              {board.effort.by_run.length ? (
                <ul className="space-y-2.5 p-4">
                  {board.effort.by_run.map((r, i) => (
                    <li key={r.run_id}>
                      <div className="flex items-baseline gap-2 text-[12.5px]">
                        <Link href={`/runs/${r.run_id}`} className="min-w-0 truncate font-medium hover:text-signal">{r.title}</Link>
                        <span className="ml-auto shrink-0 font-mono text-[11px] text-graphite">{r.calls} calls · {figure(r.seconds / 3600, "hours")}</span>
                      </div>
                      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-mist">
                        <div className="bar-grow h-full rounded-full bg-gradient-to-r from-signal to-s2-indigo-700"
                             style={{ width: `${Math.max(2, (r.seconds / (board.effort.by_run[0].seconds || 1)) * 100)}%`, animationDelay: `${i * 60}ms` }} />
                      </div>
                    </li>
                  ))}
                  <li className="pt-1 text-[11.5px] text-graphite">
                    {figure(board.effort.model_seconds / 3600, "hours")} of model time in {board.days} days. <Link href="/observability" className="font-medium text-signal hover:underline">Observability</Link> has every call.
                  </li>
                </ul>
              ) : <Nothing icon="spark">No model was asked anything in these {board.days} days.</Nothing>}
            </Card>
          </div>

          <Card title="Applications" id="applications"
                right={<span>{board.applications.filter((a) => a.status === "running").length} running of {board.applications.length}</span>}>
            {board.applications.length ? (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-[13px]">
                    <thead>
                      <tr className="border-b border-rule bg-mist text-left text-[12px] text-graphite">
                        {["Application", "Status", "Address", "Quality", "Stories", "Released"].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {some("applications", board.applications, 6).map((a: BoardApplication) => {
                        const st = APP[a.status] ?? APP.stopped;
                        const under = a.score !== null && board.delivery.threshold !== null && a.score < board.delivery.threshold;
                        return (
                          <tr key={a.run_id} data-app={a.run_id} className="border-b border-rule/70 align-middle last:border-b-0">
                            <td className="px-4 py-2.5">
                              <span className="flex items-center gap-2">
                                <Link href={`/runs/${a.run_id}`} className="font-medium hover:text-signal">{a.title}</Link>
                                {a.version && <span className="font-mono text-[11px] text-graphite">{a.version}</span>}
                                {everyone && <Department value={a.department} all={board.departments} onChange={(to) => void move(a.run_id, to)} />}
                              </span>
                            </td>
                            <td className="px-4 py-2.5"><span className={`whitespace-nowrap rounded-full px-2 py-[1px] text-[11px] font-medium ${st.pill}`}>{st.label}</span></td>
                            <td className="px-4 py-2.5 font-mono text-[12px]">
                              {a.status === "running" && a.url
                                ? <a href={a.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-signal hover:underline">{a.url.replace(/^https?:\/\//, "")} <Icon name="external" size={11} /></a>
                                : <span className="text-graphite">—</span>}
                            </td>
                            <td className="px-4 py-2.5">
                              {a.score !== null ? (
                                <span className="flex items-center gap-2">
                                  <span className="h-1.5 w-[64px] overflow-hidden rounded-full bg-mist">
                                    <span className={`bar-grow block h-full rounded-full ${under ? "bg-ochre" : "bg-moss"}`} style={{ width: `${a.score}%` }} />
                                  </span>
                                  <span className="font-mono text-[11.5px]">{a.score.toFixed(1)}</span>
                                </span>
                              ) : <span className="text-graphite">—</span>}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11.5px] text-graphite">
                              {a.stories?.built !== undefined ? `${a.stories.green ?? 0} of ${a.stories.built} passing` : "—"}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 text-[12px] text-graphite">
                              {a.released_at ? <>{ago(a.released_at, now)}{a.partial ? <span className="ml-1.5 rounded-full bg-ochre/10 px-1.5 text-[10.5px] text-ochre">in part</span> : null}</> : "not yet"}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                {board.applications.length > 6 && (
                  <button type="button" onClick={() => toggle("applications")} className="w-full border-t border-rule px-4 py-2 text-left text-[12.5px] font-medium text-signal hover:bg-mist">
                    {open.applications ? "Show the first six" : `Show all ${board.applications.length}`}
                  </button>
                )}
              </>
            ) : <Nothing icon="deploy">No application has been built{everyone ? "" : ` for ${title}`} yet. Every run starts its application before the release decision.</Nothing>}
          </Card>
        </>
      )}
    </div>
  );
}
