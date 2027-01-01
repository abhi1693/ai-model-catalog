"use client";

import { Popover } from "@base-ui/react/popover";
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import {
  type KeyboardEvent,
  type ReactNode,
  useContext,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { Button } from "../atoms/button";
import { PopupContainer } from "../atoms/popup-container";
import { IconButton } from "./icon-button";
import { Picker } from "./picker";

const monthName = new Intl.DateTimeFormat("en-US", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const dayName = new Intl.DateTimeFormat("en-US", {
  dateStyle: "long",
  timeZone: "UTC",
});
const weekdays = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

function options(length: number): [string, string][] {
  return Array.from({ length }, (_, i) => {
    const n = String(i).padStart(2, "0");
    return [n, n];
  });
}

const hours = options(24);
const minutes = options(60);

// Round-trip in UTC to reject dates that JavaScript would roll into another month.
export function utcMinute(text: string) {
  const value = text.replace(" ", "T");
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(value) || value.startsWith("0000"))
    return;
  const date = new Date(value + "Z");
  if (date.toJSON()?.slice(0, 16) === value) return value + "Z";
}

function utcTimestamp(text: string, seconds: boolean) {
  if (!seconds) return utcMinute(text);
  const value = text.replace(/Z$/, "");
  const minute = utcMinute(value.slice(0, 16));
  const suffix = value.slice(16);
  if (!minute || !/^(:[0-5]\d(?:\.\d{1,6})?)?$/.test(suffix)) return;
  return minute.slice(0, -1) + suffix + "Z";
}

function moveMonth(day: Date, delta: number) {
  const next = new Date(day);
  next.setUTCMonth(next.getUTCMonth() + delta + 1, 0);
  next.setUTCDate(Math.min(day.getUTCDate(), next.getUTCDate()));
  return next;
}

function Calendar({
  value,
  change,
}: {
  value: string;
  change: (text: string) => void;
}) {
  const [today] = useState(() => new Date().toISOString().slice(0, 16));
  const initial = value || today;
  const [cursor, setCursor] = useState(
    () => new Date(initial.slice(0, 10) + "T00:00Z"),
  );
  const active = useRef<HTMLButtonElement>(null);
  const focusDay = useRef(false);
  // Move keyboard focus before a following Enter can select the previous day.
  useLayoutEffect(() => {
    if (focusDay.current) active.current?.focus();
    focusDay.current = false;
  }, [cursor]);
  const first = new Date(cursor);
  first.setUTCDate(1);
  const monthEnd = new Date(cursor);
  monthEnd.setUTCMonth(cursor.getUTCMonth() + 1, 0);
  const days = monthEnd.getUTCDate();
  const hour = initial.slice(11, 13);
  const minute = initial.slice(14, 16);
  const date = initial.slice(0, 10);
  const seconds = initial.slice(16).replace(/Z$/, "");

  function move(next: Date, focus = false) {
    if (next.getUTCFullYear() < 1 || next.getUTCFullYear() > 9999) return;
    focusDay.current = focus;
    setCursor(next);
  }
  function navigate(e: KeyboardEvent) {
    const offsets: Record<string, number> = {
      ArrowLeft: -1,
      ArrowRight: 1,
      ArrowUp: -7,
      ArrowDown: 7,
      Home: -cursor.getUTCDay(),
      End: 6 - cursor.getUTCDay(),
    };
    if (e.key === "PageUp" || e.key === "PageDown") {
      move(moveMonth(cursor, e.key === "PageUp" ? -1 : 1), true);
    } else if (Object.hasOwn(offsets, e.key)) {
      const next = new Date(cursor);
      next.setUTCDate(cursor.getUTCDate() + offsets[e.key]);
      move(next, true);
    } else return;
    e.preventDefault();
  }
  return (
    <Popover.Popup
      className="calendar-menu"
      aria-label="Choose date and time"
      initialFocus={active}
      finalFocus
    >
      <div className="calendar-header">
        <IconButton
          icon={ChevronLeft}
          label="Previous month"
          onClick={() => move(moveMonth(cursor, -1))}
        />
        <strong aria-live="polite">{monthName.format(cursor)}</strong>
        <IconButton
          icon={ChevronRight}
          label="Next month"
          onClick={() => move(moveMonth(cursor, 1))}
        />
      </div>
      <div className="calendar-days">
        {weekdays.map((d) => (
          <span key={d} aria-hidden>
            {d}
          </span>
        ))}
        {Array.from({ length: days }, (_, i) => {
          const day = new Date(first);
          day.setUTCDate(i + 1);
          const key = day.toISOString().slice(0, 10);
          const current = cursor.getUTCDate() === i + 1;
          return (
            <Button
              key={key}
              ref={current ? active : undefined}
              tabIndex={current ? 0 : -1}
              aria-current={key === today.slice(0, 10) ? "date" : undefined}
              aria-pressed={date === key}
              aria-label={dayName.format(day)}
              style={
                i === 0 ? { gridColumnStart: first.getUTCDay() + 1 } : undefined
              }
              onKeyDown={navigate}
              onClick={() => {
                setCursor(day);
                change(key + " " + hour + ":" + minute + seconds);
              }}
            >
              {i + 1}
            </Button>
          );
        })}
      </div>
      <div className="calendar-clock">
        <span>Time (UTC)</span>
        <Picker
          name="Hour"
          value={hour}
          options={hours}
          choose={(h) => change(date + " " + h + ":" + minute + seconds)}
        />
        <span aria-hidden>:</span>
        <Picker
          name="Minute"
          value={minute}
          options={minutes}
          choose={(m) => change(date + " " + hour + ":" + m + seconds)}
        />
      </div>
      <div className="calendar-actions">
        <Popover.Close onClick={() => change("")}>Clear</Popover.Close>
        <Popover.Close
          onClick={() => change(date + " " + hour + ":" + minute + seconds)}
        >
          Done
        </Popover.Close>
      </div>
    </Popover.Popup>
  );
}

export function DateTimeField({
  label,
  name,
  seconds = false,
  required = false,
  onChange,
}: {
  label: ReactNode;
  name?: string;
  seconds?: boolean;
  required?: boolean;
  onChange?: (value?: string) => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [invalid, setInvalid] = useState(false);
  const container = useContext(PopupContainer);
  const format = seconds ? "YYYY-MM-DD HH:mm[:ss]" : "YYYY-MM-DD HH:mm";
  const hint = "Enter a valid UTC date and time in " + format + " format.";
  const value = utcTimestamp(text, seconds);
  function change(next: string) {
    const time = utcTimestamp(next, seconds);
    setText(next.replace("T", " "));
    setInvalid(false);
    input.current?.setCustomValidity(next && !time ? hint : "");
    onChange?.(time);
  }
  return (
    <div className="form-field time-field">
      <label htmlFor={id}>{label}</label>
      <div className="field-input">
        <input
          ref={input}
          id={id}
          type="text"
          autoComplete="off"
          spellCheck={false}
          required={required}
          placeholder={format}
          value={text}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? id + "-error" : undefined}
          onChange={(event) => change(event.currentTarget.value)}
          onInvalid={(event) => {
            event.preventDefault();
            setInvalid(true);
            event.currentTarget.focus();
          }}
        />
        <Popover.Root>
          <Popover.Trigger aria-label="Choose date and time">
            <CalendarDays size={16} aria-hidden />
          </Popover.Trigger>
          <Popover.Portal container={container}>
            <Popover.Positioner
              className="picker-layer"
              sideOffset={6}
              collisionPadding={8}
              align="end"
            >
              <Calendar value={value ?? ""} change={change} />
            </Popover.Positioner>
          </Popover.Portal>
        </Popover.Root>
      </div>
      {name && <input type="hidden" name={name} value={value ?? ""} />}
      {invalid && (
        <span id={id + "-error"} role="alert">
          {hint}
        </span>
      )}
    </div>
  );
}
