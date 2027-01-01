import assert from "node:assert/strict";
import { test } from "node:test";
import { addDays, clock, dayIn, minutesOf, timeIn } from "./dates.ts";

test("a moment belongs to the restaurant's day, not to the reader's", () => {
  const late = "2026-07-05T18:45:00Z"; // a quarter past midnight in India
  assert.equal(dayIn(late, "Asia/Kolkata"), "2026-07-06");
  assert.equal(dayIn(late, "UTC"), "2026-07-05");
  assert.match(timeIn(late, "Asia/Kolkata", "en"), /^12:15\sam$/i);
});

test("days and clock times", () => {
  assert.equal(addDays("2026-02-27", 3), "2026-03-02");
  assert.equal(clock(25 * 60), "01:00");
  assert.equal(minutesOf("23:30"), 1410);
});
