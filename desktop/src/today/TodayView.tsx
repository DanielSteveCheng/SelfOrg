// The Today tab. It owns the selected day (like the TUI's TodayView): panels report a new day
// with onDay and every panel follows. Today-wide keys live here; panel keys live on each panel,
// so they only apply while focus is inside that panel.
import { useCallback, useRef, useState } from "react";
import { api } from "../api";
import { Toolbar } from "../components/ui";
import { useApp } from "../context";
import type { CalendarMode } from "../types";
import { addDays, addMonths, isTyping, keyOf, todayIso, useInterval } from "../util";
import CalendarPanel, { type CalendarHandle } from "./CalendarPanel";
import Greeting from "./Greeting";
import StocksPanel from "./StocksPanel";
import TaskPanel from "./TaskPanel";

const MODES: CalendarMode[] = ["day", "week", "month"];

export default function TodayView({ active }: { active: boolean }) {
  const { state } = useApp();
  const [day, setDay] = useState(todayIso());
  const [mode, setMode] = useState<CalendarMode>(
    MODES.includes(state.calendar_view as CalendarMode) ? (state.calendar_view as CalendarMode) : "month",
  );
  const [showRadar, setShowRadar] = useState(state.show_radar !== false);
  const [version, setVersion] = useState(0); // bumped when tasks change, so the calendar shows new due dates
  const calendar = useRef<CalendarHandle>(null);
  const today = useRef(todayIso());

  // After midnight, follow the new day if the old "today" was selected.
  useInterval(() => {
    const now = todayIso();
    if (now !== today.current) {
      setDay((d) => (d === today.current ? now : d));
      today.current = now;
    }
  }, 60_000);

  const changeMode = useCallback((m: CalendarMode) => {
    setMode(m);
    void api.put("/state/calendar_view", { value: m }); // shared with the terminal app
  }, []);

  // ‹ / › step by the current view's unit (day, week or month), like the TUI's calendar.
  const step = (dir: number) =>
    setDay((d) => (mode === "month" ? addMonths(d, dir) : addDays(d, dir * (mode === "week" ? 7 : 1))));

  const actions = {
    prevDay: () => setDay((d) => addDays(d, -1)),
    nextDay: () => setDay((d) => addDays(d, 1)),
    prevMonth: () => setDay((d) => addMonths(d, -1)),
    nextMonth: () => setDay((d) => addMonths(d, 1)),
    goToday: () => setDay(todayIso()),
    newEvent: () => calendar.current?.newEvent(),
    toggleRadar: () =>
      setShowRadar((s) => {
        void api.put("/state/show_radar", { value: !s });
        return !s;
      }),
    cycleView: () => changeMode(MODES[(MODES.indexOf(mode) + 1) % MODES.length]),
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (isTyping(e) || e.defaultPrevented) return;
    const run = (
      {
        "[": actions.prevDay,
        "]": actions.nextDay,
        "{": actions.prevMonth,
        "}": actions.nextMonth,
        t: actions.goToday,
        c: actions.newEvent,
        w: actions.toggleRadar,
        v: actions.cycleView,
      } as Record<string, () => void>
    )[keyOf(e) ?? ""];
    if (run) {
      e.preventDefault();
      run();
    }
  };

  const unit = mode === "month" ? "month" : mode === "week" ? "week" : "day";
  const nav = (
    <div className="flex items-center gap-2">
      <Toolbar
        items={[
          ["‹", () => step(-1), `Previous ${unit}  ·  keys: [ previous day, { previous month`],
          ["Today", actions.goToday, "Go to today (t)"],
          ["›", () => step(1), `Next ${unit}  ·  keys: ] next day, } next month`],
        ]}
      />
      <div role="radiogroup" aria-label="Calendar view" title="Day / week / month (v)" className="flex rounded-md border border-line p-0.5">
        {MODES.map((m) => (
          <button
            key={m}
            role="radio"
            aria-checked={mode === m}
            onClick={() => changeMode(m)}
            className={`rounded px-2.5 py-0.5 text-[0.85rem] capitalize ${
              mode === m ? "bg-accent text-on-accent" : "text-muted hover:text-fg"
            }`}
          >
            {m}
          </button>
        ))}
      </div>
      <Toolbar
        items={[
          ["＋ Event", actions.newEvent, "New event on the selected day (c)"],
          [showRadar ? "Hide radar" : "Radar", actions.toggleRadar, "Show or hide the weather radar (w)"],
        ]}
      />
    </div>
  );

  return (
    <div className="grid h-full grid-rows-[auto_minmax(0,1fr)] gap-3 p-3" onKeyDown={onKeyDown}>
      <Greeting showRadar={showRadar} active={active} />
      <div className="grid min-h-0 grid-cols-[minmax(300px,27rem)_minmax(0,1fr)] gap-3">
        <div className="grid min-h-0 grid-rows-[minmax(0,1fr)_minmax(0,auto)] gap-3">
          <TaskPanel day={day} onChanged={() => setVersion((v) => v + 1)} active={active} />
          <StocksPanel active={active} />
        </div>
        <CalendarPanel
          ref={calendar}
          day={day}
          mode={mode}
          version={version}
          nav={nav}
          onDay={setDay}
          onMode={changeMode}
          active={active}
        />
      </div>
    </div>
  );
}
