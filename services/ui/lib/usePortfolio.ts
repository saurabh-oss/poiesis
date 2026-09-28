"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, portfolioSocket, type BoardEvent, type BoardLine, type ExecutiveBoard, type PortfolioLine } from "./api";

export type LiveState = "connecting" | "live" | "reconnecting" | "paused";
export type Moved = { by: number; at: number };

const QUIET_AGENTS = new Set(["tracker", "system"]);
const SOON = 600;            // after something that matters
const LATER = 5000;          // after a line of narration: at most this often
const BY_THE_CLOCK = 30000;  // for what moves with time (how long a decision has waited)
const WITHOUT_A_LINE = 5000; // while the connection is away

/**
 * The executive board, kept up to date.
 *
 * Every run's lines arrive on one socket as they are said. A line that matters (a decision
 * asked for or made, a story built, a release) joins what is happening at once and the board
 * is read again; any other line becomes that run's latest word. While the socket is away the
 * board is read every few seconds instead, and it is read by the clock in any case.
 */
export function usePortfolio(department: string, days: number, paused: boolean) {
  const [board, setBoard] = useState<ExecutiveBoard | null>(null);
  const [state, setState] = useState<LiveState>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [lines, setLines] = useState<Record<string, BoardLine>>({});
  const [arrived, setArrived] = useState<BoardEvent[]>([]);
  const [moved, setMoved] = useState<Record<string, Moved>>({});
  const [since, setSince] = useState<Record<string, number>>({});     // when each line reached this board
  const [loadedAt, setLoadedAt] = useState(0);
  const [missed, setMissed] = useState(0);

  const scope = `${department}:${days}`;
  const shown = useRef<{ scope: string; values: Record<string, number | null>; said: Set<string> }>({ scope: "", values: {}, said: new Set() });
  const want = useRef({ department, days, paused });
  want.current = { department, days, paused };
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastLoad = useRef(0);

  const load = useCallback(async () => {
    const asked = `${want.current.department}:${want.current.days}`;
    try {
      const next = await api.executive(want.current.department, want.current.days);
      if (asked !== `${want.current.department}:${want.current.days}`) return;   // the question changed meanwhile
      const values = Object.fromEntries(next.tiles.map((t) => [t.key, t.value]));
      if (shown.current.scope === asked) {
        const now = Date.now();
        const changes: Record<string, Moved> = {};
        for (const t of next.tiles) {
          const before = shown.current.values[t.key];
          if (before !== undefined && before !== t.value) changes[t.key] = { by: (t.value ?? 0) - (before ?? 0), at: now };
        }
        if (Object.keys(changes).length) setMoved((m) => ({ ...m, ...changes }));
        // A line this board had not shown is new to it, however it arrived.
        const unseen = next.feed.filter((e) => !shown.current.said.has(e.id)).map((e) => e.id);
        if (unseen.length) setSince((all) => ({ ...Object.fromEntries(unseen.map((id) => [id, now])), ...all }));
      } else {
        setMoved({});
      }
      shown.current = { scope: asked, values, said: new Set(next.feed.map((e) => e.id)) };
      lastLoad.current = Date.now();
      setBoard(next);
      setArrived((list) => list.filter((e) => !next.feed.some((f) => f.id === e.id || (f.run_id === e.run_id && f.headline === e.headline))));
      setLoadedAt(Date.now());
      setError(null);
    } catch {
      setError("The orchestrator is not answering on port 8080.");
    }
  }, []);

  const soon = useCallback((within: number) => {
    if (want.current.paused) return;
    const wait = within === SOON ? SOON : Math.max(SOON, LATER - (Date.now() - lastLoad.current));
    if (timer.current) {
      if (within !== SOON) return;          // one is on its way already
      clearTimeout(timer.current);
    }
    timer.current = setTimeout(() => { timer.current = null; void load(); }, wait);
  }, [load]);

  // The question changed: what was shown answers another one.
  useEffect(() => {
    setBoard(null);
    setArrived([]);
    setLines({});
    void load();
  }, [scope, load]);

  // By the clock, and more often while the connection is away.
  useEffect(() => {
    if (paused) return;
    const every = state === "live" ? BY_THE_CLOCK : WITHOUT_A_LINE;
    const t = setInterval(() => { void load(); }, every);
    return () => clearInterval(t);
  }, [paused, state, load]);

  // Resumed: whatever was missed is read at once.
  useEffect(() => {
    if (!paused && missed) {
      setMissed(0);
      void load();
    }
  }, [paused, missed, load]);

  useEffect(() => {
    let alive = true;
    let socket: WebSocket | null = null;
    let again: ReturnType<typeof setTimeout> | null = null;
    let beat: ReturnType<typeof setInterval> | null = null;
    let tries = 0;

    const hear = (line: PortfolioLine) => {
      const mine = want.current.department === "all" || line.department === want.current.department;
      // A run nobody has placed yet may be this department's: the board is read again, which places it.
      if (!mine && line.department !== null) return;
      if (want.current.paused) { setMissed((n) => n + 1); return; }
      if (mine && line.level !== "gate" && !QUIET_AGENTS.has(line.agent) && line.at) {
        setLines((all) => ({ ...all, [line.run_id]: { at: line.at!, agent: line.agent, stage: line.stage, level: line.level, message: line.message } }));
      }
      if (line.milestone) {
        const m = line.milestone;
        if (mine && line.id && line.at) {
          const id = line.id;
          setSince((all) => (all[id] ? all : { ...all, [id]: Date.now() }));
          setArrived((list) => list.some((e) => e.id === line.id || (e.run_id === line.run_id && e.headline === m.headline)) ? list
            : [{ id: line.id!, at: line.at!, run_id: line.run_id, title: line.title, department: line.department, agent: line.agent,
                 stage: line.stage, kind: m.kind, tone: m.tone, headline: m.headline }, ...list].slice(0, 40));
        }
        soon(SOON);
      } else {
        soon(LATER);
      }
    };

    const connect = () => {
      if (!alive) return;
      try {
        socket = portfolioSocket();
      } catch {
        again = setTimeout(connect, 5000);
        return;
      }
      socket.onopen = () => {
        if (!alive) return;
        tries = 0;
        setState("live");
        void load();                         // whatever happened while it was away
        beat = setInterval(() => { if (socket?.readyState === WebSocket.OPEN) socket.send("ping"); }, 25000);
      };
      socket.onmessage = (m) => {
        try { hear(JSON.parse(m.data) as PortfolioLine); } catch { /* not a line */ }
      };
      socket.onclose = () => {
        if (beat) clearInterval(beat);
        if (!alive) return;
        setState("reconnecting");
        tries += 1;
        again = setTimeout(connect, Math.min(15000, 1500 * tries));
      };
      socket.onerror = () => socket?.close();
    };
    connect();

    return () => {
      alive = false;
      if (again) clearTimeout(again);
      if (beat) clearInterval(beat);
      if (timer.current) { clearTimeout(timer.current); timer.current = null; }
      socket?.close();
    };
  }, [load, soon]);

  return { board, state: paused ? ("paused" as LiveState) : state, error, lines, arrived, moved, since, loadedAt, missed, refresh: load };
}
