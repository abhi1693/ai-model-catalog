import "./dom";
import assert from "node:assert/strict";
import test, { afterEach } from "node:test";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ChoiceField } from "../../src/ui/molecules/choice-field";
import {
  DateTimeField,
  utcMinute,
} from "../../src/ui/molecules/date-time-field";
import { NumberField } from "../../src/ui/molecules/number-field";
import { SearchField } from "../../src/ui/molecules/search-field";

afterEach(cleanup);

void test("a UTC minute round-trips without local time conversion or date rollover", () => {
  assert.equal(utcMinute("2028-02-29 00:05"), "2028-02-29T00:05Z");
  assert.equal(utcMinute("2027-06-30T23:59"), "2027-06-30T23:59Z");
  for (const text of [
    "",
    "0000-01-01 00:00",
    "2027-02-29 00:00",
    "2027-01-31 24:00",
    "2027-15-31 01:00",
    "2027-08-02 12:60",
    "2027-01-01T06:00+06:00",
  ])
    assert.equal(utcMinute(text), undefined, text);
});

void test("calendar navigation clips a long month and respects the supported year range", async () => {
  const updates: (string | undefined)[] = [];
  render(
    <DateTimeField label="UTC" onChange={(value) => updates.push(value)} />,
  );
  const input = screen.getByRole("textbox", { name: "UTC" });
  const setTime = (value: string) =>
    fireEvent.change(input, { target: { value } });
  const button = (name: string) => screen.getByRole("button", { name });
  setTime("2027-02-29 15:41");
  fireEvent.invalid(input);
  assert.equal(document.activeElement, input);
  assert.match(screen.getByRole("alert").textContent ?? "", /YYYY-MM-DD/);
  setTime("2028-03-31T15:41");
  assert.equal(screen.queryByRole("alert"), null);
  fireEvent.click(button("Choose date and time"));
  await screen.findByRole("dialog");
  fireEvent.click(button("Previous month"));
  fireEvent.click(button("February 29, 2028"));
  assert.equal(updates.at(-1), "2028-02-29T15:41Z");
  fireEvent.click(button("Next month"));
  const press = (name: string, key: string) =>
    fireEvent.keyDown(button(name), { key });
  press("March 29, 2028", "PageUp");
  assert.equal(
    document.activeElement?.getAttribute("aria-label"),
    "February 29, 2028",
  );
  press("February 29, 2028", "PageDown");
  press("March 29, 2028", "ArrowUp");
  press("March 22, 2028", "ArrowDown");
  assert.equal(press("March 29, 2028", "Tab"), true);
  fireEvent.click(button("Clear"));
  assert.equal(updates.at(-1), undefined);
  for (const [value, name, key] of [
    ["0001-01-01 00:00", "January 1, 1", "ArrowLeft"],
    ["9999-12-31 23:59", "December 31, 9999", "ArrowRight"],
  ]) {
    setTime(value);
    fireEvent.click(button("Choose date and time"));
    await screen.findByRole("dialog");
    press(name, key);
    assert.equal(button(name).getAttribute("aria-pressed"), "true");
    fireEvent.click(button("Done"));
    assert.equal(updates.at(-1), utcMinute(value));
  }
});

void test("a blank execution time opens the calendar on today in UTC", async () => {
  render(<DateTimeField label="UTC" onChange={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Choose date and time" }));
  const today = await screen.findByRole("button", { current: "date" });
  assert.equal(today.getAttribute("aria-pressed"), "true");
});

void test("form errors identify the visible field and clearing search restores focus", async () => {
  const changes: string[] = [];
  render(
    <form aria-label="Workload">
      <ChoiceField
        name="route"
        label="Route"
        value=""
        options={[
          ["", "Choose"],
          ["x", "X"],
        ]}
        requiredMessage="Select a route."
        choose={(value) => changes.push(value)}
      />
      <NumberField
        name="count"
        label="Count"
        placeholder="1"
        min={1}
        max={10}
        value={0}
        required
        decimal={false}
        onChange={() => {}}
      />
      <SearchField
        label="Search"
        value="model"
        onChange={(value) => changes.push(value)}
      />
    </form>,
  );
  const form = await screen.findByRole<HTMLFormElement>("form");
  const hidden = form.elements.namedItem("route");
  assert.ok(hidden instanceof HTMLElement);
  fireEvent.invalid(hidden);
  const route = screen.getByRole("combobox", { name: "Route" });
  assert.equal(document.activeElement, route);
  assert.equal(route.getAttribute("aria-invalid"), "true");
  const count = screen.getByRole("spinbutton");
  fireEvent.invalid(count);
  assert.equal(count.getAttribute("aria-invalid"), "true");
  assert.equal(document.activeElement, count);
  fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
  assert.equal(document.activeElement, screen.getByRole("searchbox"));
  assert.deepEqual(changes, [""]);
});

void test("a form can submit exact UTC seconds without exposing a browser date picker", () => {
  const times: (string | undefined)[] = [];
  const view = render(
    <form>
      <DateTimeField
        name="since"
        label="Since (UTC)"
        seconds
        onChange={(value) => times.push(value)}
      />
    </form>,
  );
  const field = screen.getByRole("textbox", { name: "Since (UTC)" });
  const form = view.container.querySelector("form");
  assert.ok(form);
  fireEvent.change(field, { target: { value: "2028-02-29 12:23:03.12" } });
  assert.equal(times.at(-1), "2028-02-29T12:23:03.12Z");
  assert.equal(new window.FormData(form).get("since"), times.at(-1));
  fireEvent.change(field, { target: { value: "2028-02-29 12:23:65" } });
  assert.equal(times.at(-1), undefined);
  assert.equal(form.checkValidity(), false);
  fireEvent.change(field, { target: { value: "" } });
  assert.equal(form.checkValidity(), true);
});
