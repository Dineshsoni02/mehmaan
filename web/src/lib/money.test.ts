import assert from "node:assert/strict";
import { test } from "node:test";
import { parseRupees, rupees } from "./money.ts";

test("rupees: whole amounts, paise, Indian grouping", () => {
  assert.equal(rupees(0), "₹0");
  assert.equal(rupees(5), "₹0.05");
  assert.equal(rupees(5500), "₹55");
  assert.equal(rupees(129950), "₹1,299.50");
  assert.equal(rupees(12345678900), "₹12,34,56,789");
  assert.equal(rupees(-40), "−₹0.40");
  assert.throws(() => rupees(10.5));
});

test("parseRupees: accepts amounts, refuses the rest", () => {
  assert.equal(parseRupees("250"), 25000);
  assert.equal(parseRupees(" ₹1,250.5 "), 125050);
  assert.equal(parseRupees("0.07"), 7);
  for (const bad of ["", "abc", "1.234", "-5", "1e3", "99999999"]) {
    assert.equal(parseRupees(bad), null, bad);
  }
});
