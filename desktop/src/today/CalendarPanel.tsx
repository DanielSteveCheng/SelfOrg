// Calendar (day / week / month) on FullCalendar. Shows your events, subscribed calendars,
// task due dates and Canvas items (the API merges them). Click a day = select it,
// double-click = open the day view, drag on the time grid = new event.
import type { DatesSetArg, EventClickArg, EventInput, EventSourceFuncArg } from "@fullcalendar/core";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin from "@fullcalendar/interaction";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { forwardRef, type ReactNode, useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import { api, desktop, errorText } from "../api";
import { useToast } from "../components/toast";
import { Button, ChoiceDialog, Dialog, Panel, Toolbar } from "../components/ui";
import { EVENT_HEX } from "../theme";
import type { CalEvent, CalendarMode } from "../types";
import { addDays, fmtDay, hhmm, isoOf, isTyping, keyOf, useInterval, useOnFocus, handleKeys } from "../util";
import EventDialog, { type EventDefaults } from "./EventDialog";
import FeedsDialog from "./FeedsDialog";

const VIEW: Record<CalendarMode, string> = { day: "timeGridDay", week: "timeGridWeek", month: "dayGridMonth" };

export interface CalendarHandle {
  newEvent(): void;
}

type Open =
  | { type: "edit"; event?: CalEvent; defaults?: EventDefaults }
  | { type: "info"; event: CalEvent }
  | { type: "delete"; event: CalEvent }
  | { type: "feeds" }
  | null;

interface Props {
  day: string;
  mode: CalendarMode;
  version: number;
  nav: ReactNode;
  onDay(day: string): void;
  onMode(mode: CalendarMode): void;
  active: boolean;
}

function toInput(e: CalEvent, id: string): EventInput {
  const hex = EVENT_HEX[e.color] ?? EVENT_HEX.magenta;
  return {
    id,
    title: e.location ? `${e.title} · ${e.location}` : e.title,
    start: e.start ? `${e.day}T${e.start}` : e.day,
    end: e.end ? `${e.day}T${e.end}` : undefined,
    allDay: !e.start,
    backgroundColor: `${hex}38`,
    borderColor: hex,
    textColor: "var(--so-text)",
    classNames: e.editable ? [] : ["so-readonly"],
  };
}

const CalendarPanel = forwardRef<CalendarHandle, Props>(function CalendarPanel(
  { day, mode, version, nav, onDay, onMode, active },
  ref,
) {
  const toast = useToast();
  const cal = useRef<FullCalendar>(null);
  const byId = useRef(new Map<string, CalEvent>());
  const lastClick = useRef({ day: "", t: 0 });
  const [title, setTitle] = useState("");
  const [open, setOpen] = useState<Open>(null);

  useImperativeHandle(ref, () => ({ newEvent: () => setOpen({ type: "edit", defaults: { day } }) }), [day]);

  // Day and week views open just before the first timed event, or at 8:00 (like the TUI).
  // Only once per visible range, so the 60-second refresh never jumps the scroll.
  const scrolledFor = useRef("");
  const scrollToFirst = (rangeKey: string, events: CalEvent[]) => {
    const c = cal.current?.getApi();
    if (!c || c.view.type === VIEW.month || scrolledFor.current === rangeKey + c.view.type) return;
    scrolledFor.current = rangeKey + c.view.type;
    const starts = events.map((e) => e.start).filter((s): s is string => !!s).sort();
    let target = "08:00:00";
    if (starts.length) {
      const [h, m] = starts[0].split(":").map(Number);
      const minutes = Math.max(0, h * 60 + m - 30);
      target = `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}:00`;
    }
    requestAnimationFrame(() => c.scrollToTime(target));
  };

  const fetchEvents = useCallback(
    (info: EventSourceFuncArg, success: (events: EventInput[]) => void, failure: (err: Error) => void) => {
      const start = isoOf(info.start);
      const end = addDays(isoOf(info.end), -1); // FullCalendar's end is exclusive
      api
        .get<CalEvent[]>(`/calendar/events?start=${start}&end=${end}`)
        .then((events) => {
          const map = new Map<string, CalEvent>();
          success(
            events.map((e, i) => {
              map.set(String(i), e);
              return toInput(e, String(i));
            }),
          );
          byId.current = map;
          scrollToFirst(info.startStr, events);
        })
        .catch((err) => failure(err));
    },
    [],
  );

  // Task dots per day: {day: [open, done]} for the visible range (read-only, no carry-over).
  const [counts, setCounts] = useState<Record<string, [number, number]>>({});
  const range = useRef({ start: "", end: "" });
  const loadCounts = useCallback(async () => {
    const { start, end } = range.current;
    if (!start) return;
    try {
      setCounts(await api.get<Record<string, [number, number]>>(`/tasks/summary?start=${start}&end=${end}`));
    } catch {
      /* the dots are a hint; the task list reports real errors */
    }
  }, []);

  const refetch = useCallback(() => {
    cal.current?.getApi().refetchEvents();
    void loadCounts();
  }, [loadCounts]);

  // FullCalendar measures its box once. The header above (weather, radar) finishes loading
  // later and changes the space left, so re-measure whenever the box changes size.
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!box.current) return;
    let frame = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => cal.current?.getApi().updateSize());
    });
    observer.observe(box.current);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, []);

  // Follow the selected day and view.
  useEffect(() => {
    const c = cal.current?.getApi();
    if (!c) return;
    if (c.view.type !== VIEW[mode]) c.changeView(VIEW[mode], day);
    else c.gotoDate(day);
  }, [day, mode]);

  useEffect(() => {
    if (version) refetch();
  }, [version, refetch]);
  useInterval(() => active && refetch(), 60_000); // background syncs (calendars, Canvas) land here
  useOnFocus(refetch);

  const focusedEvent = (): CalEvent | undefined => {
    const el = (document.activeElement as HTMLElement | null)?.closest<HTMLElement>("[data-ev]");
    return el ? byId.current.get(el.dataset.ev!) : undefined;
  };

  const openEvent = (ev: CalEvent) => {
    if (ev.kind === "task") return onDay(ev.day); // a due date: jump to that day (edit it in the task list)
    setOpen(ev.editable ? { type: "edit", event: ev } : { type: "info", event: ev });
  };

  const actions = {
    newEvent: () => setOpen({ type: "edit", defaults: { day } }),
    edit: () => {
      const ev = focusedEvent();
      if (ev) openEvent(ev);
      else toast("Select an event first (Tab to it, or click it).", { kind: "warning" });
    },
    remove: () => {
      const ev = focusedEvent();
      if (!ev) return toast("Select an event first (Tab to it).", { kind: "warning" });
      if (!ev.editable) return toast("That event is read-only here.", { kind: "warning" });
      setOpen({ type: "delete", event: ev });
    },
  };

  const doDelete = async (event: CalEvent, scope: "series" | "occurrence") => {
    try {
      await api.post("/calendar/events/delete", { event, scope });
      refetch();
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (isTyping(e) || open) return;
    const map: Record<string, () => void> = {
      n: actions.newEvent,
      e: actions.edit,
      d: actions.remove,
      Delete: actions.remove,
    };
    handleKeys(e, map);
  };

  return (
    <Panel
      label="Calendar"
      title={title}
      right={nav}
      onKeyDown={onKeyDown}
      toolbar={
        <Toolbar
          items={[
            ["New event", actions.newEvent, "New event on the selected day (n, or c anywhere on Today)"],
            ["Edit", actions.edit, "Edit the focused event (e / Enter)"],
            ["Delete", actions.remove, "Delete the focused event (d / Delete)"],
            null,
            ["Calendars…", () => setOpen({ type: "feeds" }), "Subscribed Google / Outlook calendars"],
          ]}
        />
      }
      bodyClass="p-2"
    >
      <div ref={box} className="h-full">
        <FullCalendar
          ref={cal}
          plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin]}
          initialView={VIEW[mode]}
          initialDate={day}
          headerToolbar={false}
          height="100%"
          firstDay={0} // weeks start on Sunday
          nowIndicator
          selectable
          selectMirror
          selectMinDistance={5}
          eventInteractive
          dayMaxEvents
          slotDuration="00:30:00"
          scrollTime="08:00:00"
          allDayText="all day"
          eventTimeFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
          slotLabelFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
          events={fetchEvents}
          datesSet={(arg: DatesSetArg) => {
            setTitle(arg.view.title);
            range.current = { start: isoOf(arg.start), end: addDays(isoOf(arg.end), -1) };
            void loadCounts();
          }}
          dayCellContent={(arg) =>
            arg.view.type === "dayGridMonth" ? (
              <span className="inline-flex items-center gap-1.5">
                <TaskDots counts={counts[isoOf(arg.date)]} />
                {arg.dayNumberText}
              </span>
            ) : (
              true
            )
          }
          dayHeaderContent={(arg) =>
            arg.view.type === "dayGridMonth" ? (
              true
            ) : (
              // Week / day headers: click = select that day, double-click = its day view.
              <span
                className="inline-flex cursor-pointer items-center gap-1.5"
                onClick={() => onDay(isoOf(arg.date))}
                onDoubleClick={() => onMode("day")}
              >
                {arg.text}
                <TaskDots counts={counts[isoOf(arg.date)]} />
              </span>
            )
          }
          dayCellClassNames={(arg) => (mode !== "day" && isoOf(arg.date) === day ? ["so-selected-day"] : [])}
          eventDidMount={(arg) => {
            arg.el.dataset.ev = arg.event.id;
            const ev = byId.current.get(arg.event.id);
            if (ev) arg.el.title = [ev.title, ev.time_label, ev.location, ev.repeat_label].filter(Boolean).join(" · ");
          }}
          eventClick={(arg: EventClickArg) => {
            arg.jsEvent.preventDefault();
            const ev = byId.current.get(arg.event.id);
            if (ev) openEvent(ev);
          }}
          dateClick={(arg) => {
            const d = isoOf(arg.date);
            if (arg.view.type === VIEW.day && !arg.allDay) {
              // Day view: clicking an empty time starts a 1-hour event there.
              const end = new Date(arg.date.getTime() + 60 * 60_000);
              onDay(d);
              setOpen({
                type: "edit",
                defaults: { day: d, start: hhmm(arg.date), end: isoOf(end) === d ? hhmm(end) : "23:59" },
              });
              return;
            }
            const now = Date.now();
            if (lastClick.current.day === d && now - lastClick.current.t < 400) onMode("day");
            lastClick.current = { day: d, t: now };
            onDay(d);
          }}
          select={(arg) => {
            cal.current?.getApi().unselect();
            const d = isoOf(arg.start);
            onDay(d);
            setOpen({
              type: "edit",
              defaults: arg.allDay ? { day: d } : { day: d, start: hhmm(arg.start), end: hhmm(arg.end) },
            });
          }}
        />
      </div>

      {open?.type === "edit" && (
        <EventDialog
          event={open.event}
          defaults={open.defaults}
          onClose={() => setOpen(null)}
          onSaved={refetch}
          onDelete={(ev) => setOpen({ type: "delete", event: ev })}
        />
      )}
      {open?.type === "info" && <EventInfo event={open.event} onClose={() => setOpen(null)} />}
      {open?.type === "feeds" && <FeedsDialog onClose={() => setOpen(null)} onChanged={refetch} />}
      {open?.type === "delete" &&
        (open.event.repeat ? (
          <ChoiceDialog
            title="Delete a repeating event"
            message={
              <>
                “{open.event.title}” repeats ({open.event.repeat_label.toLowerCase()}). Delete just{" "}
                {fmtDay(open.event.day, { weekday: "long", month: "long", day: "numeric" })}, or every repeat?
              </>
            }
            choices={[
              { label: "Only this day", key: "o", run: () => void doDelete(open.event, "occurrence") },
              { label: "All repeats", key: "a", run: () => void doDelete(open.event, "series"), variant: "danger" },
            ]}
            onClose={() => setOpen(null)}
          />
        ) : (
          <ChoiceDialog
            title="Delete event"
            message={<>Delete “{open.event.title}” on {fmtDay(open.event.day)}?</>}
            choices={[{ label: "Delete", key: "d", run: () => void doDelete(open.event, "series"), variant: "danger" }]}
            onClose={() => setOpen(null)}
          />
        ))}
    </Panel>
  );
});

export default CalendarPanel;

const MAX_DOTS = 5;

/** One dot per task, like the terminal app: filled orange = open, green ring = done
 * (open first), capped at 5 then "+N". */
function TaskDots({ counts }: { counts?: [number, number] }) {
  if (!counts) return null;
  const [open, done] = counts;
  const shownOpen = Math.min(open, MAX_DOTS);
  const shownDone = Math.min(done, MAX_DOTS - shownOpen);
  const extra = open + done - shownOpen - shownDone;
  return (
    <span
      className="inline-flex items-center gap-0.5"
      title={`${open} open, ${done} done`}
      aria-label={`${open} open tasks, ${done} done`}
      data-task-dots={`${open}/${done}`}
    >
      {Array.from({ length: shownOpen }, (_, i) => (
        <span key={`o${i}`} className="h-2 w-2 rounded-full bg-warn" />
      ))}
      {Array.from({ length: shownDone }, (_, i) => (
        <span key={`d${i}`} className="h-2 w-2 rounded-full border-[1.5px] border-ok" />
      ))}
      {extra > 0 && <span className="text-[0.7rem] text-muted">+{extra}</span>}
    </span>
  );
}

/** Read-only events: subscribed calendars, task due dates, Canvas items. */
function EventInfo({ event, onClose }: { event: CalEvent; onClose: () => void }) {
  const where =
    event.kind === "task"
      ? "A task's due date. Edit it in the task list."
      : event.kind === "canvas"
        ? `From Canvas${event.status ? ` (${event.status})` : ""}. Synced automatically.`
        : event.from_file
          ? `From “${event.feed_name}”, an imported calendar file. Read-only: import a newer file to update it.`
          : `From ${event.feed_name ? `“${event.feed_name}”, ` : ""}a subscribed calendar (read-only here; edit it in Google / Outlook).`;
  return (
    <Dialog
      title={event.title}
      onClose={onClose}
      width="max-w-md"
      onKeyDown={(e) => {
        if (keyOf(e) === "o" && event.url) desktop.openExternal(event.url);
      }}
      footer={
        <>
          {event.url && (
            <Button variant="primary" onClick={() => desktop.openExternal(event.url!)}>
              Open in Canvas <kbd className="text-[0.7rem] opacity-70">o</kbd>
            </Button>
          )}
          <Button className="ml-auto" onClick={onClose}>
            Close
          </Button>
        </>
      }
    >
      <p className="text-[0.9rem]">
        {fmtDay(event.day, { weekday: "long", month: "long", day: "numeric", year: "numeric" })} · {event.time_label}
      </p>
      {event.location && <p className="text-[0.9rem] text-muted">{event.location}</p>}
      <p className="mt-2 text-[0.85rem] text-muted">{where}</p>
    </Dialog>
  );
}
