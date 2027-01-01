// The hero's stale-close check (site/page.html, "freshness" block): expectedClose / missedClose.
// The page is one file, so the block is cut out between its markers and run in a sandbox.
// Run: node tests/frontend/freshness.test.cjs
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const page = fs.readFileSync(path.join(__dirname, '../../site/page.html'), 'utf8');
const a = page.indexOf('/* ---------- freshness'), b = page.indexOf('/* ---------- hero');
assert.ok(a > 0 && b > a, 'freshness block markers not found in site/page.html');
const box = {};
vm.runInNewContext(page.slice(a, b) + '\nthis.F = { pastYear, expectedClose, missedClose, NYSE_CLOSED };', box);
const { expectedClose, missedClose, NYSE_CLOSED } = box.F;
const at = iso => Date.parse(iso);
const eq = assert.strictEqual;

// Last year's year-to-date figures are named so until the new year's first close (New York time).
eq(box.F.pastYear('2026-12-31', at('2027-01-04T12:00:00-05:00')), '2026');
eq(box.F.pastYear('2026-12-31', at('2026-12-31T23:30:00-05:00')), null);
eq(box.F.pastYear('2027-01-04', at('2027-01-04T18:00:00-05:00')), null);
eq(box.F.pastYear(null, at('2027-01-04T18:00:00-05:00')), null);

// Normal week (EST): Friday's close counts from 22:00 New York (16:00 + 6 h grace).
eq(expectedClose(at('2026-12-11T21:59:00-05:00')), '2026-12-10');
eq(expectedClose(at('2026-12-11T22:00:00-05:00')), '2026-12-11');
eq(missedClose('2026-12-10', at('2026-12-12T10:00:00-05:00')), '2026-12-11');
eq(missedClose('2026-12-11', at('2026-12-12T10:00:00-05:00')), null);        // data already at that close
eq(missedClose('2026-12-10', at('2026-12-11T16:30:00-05:00')), null);        // inside the grace
// Weekend and Monday morning: Friday stays the expected close.
eq(expectedClose(at('2026-12-13T12:00:00-05:00')), '2026-12-11');
eq(expectedClose(at('2026-12-14T21:59:00-05:00')), '2026-12-11');
// Daylight saving (EDT): the same rule in New York time.
eq(expectedClose(at('2026-07-09T21:59:00-04:00')), '2026-07-08');
eq(expectedClose(at('2026-07-09T22:00:00-04:00')), '2026-07-09');
// Clock changes on Sundays (2026-03-08, 2026-11-01): Friday holds across them.
eq(expectedClose(at('2026-03-08T12:00:00-04:00')), '2026-03-06');
eq(expectedClose(at('2026-11-01T12:00:00-05:00')), '2026-10-30');
// NYSE full closures are skipped.
eq(missedClose('2026-12-24', at('2026-12-26T12:00:00-05:00')), null);        // Christmas, Friday
eq(missedClose('2026-12-24', at('2026-12-28T12:00:00-05:00')), null);        // Monday before its close
eq(missedClose('2026-12-24', at('2026-12-29T03:00:00-05:00')), '2026-12-28');
eq(missedClose('2026-11-25', at('2026-11-27T10:00:00-05:00')), null);        // Thanksgiving
eq(expectedClose(at('2027-07-06T10:00:00-04:00')), '2027-07-02');            // 4 July observed on Monday 5 July
eq(expectedClose(at('2028-01-01T12:00:00-05:00')), '2027-12-31');            // New Year 2028 on a Saturday: 31 Dec trades
eq(expectedClose(at('2028-01-18T10:00:00-05:00')), '2028-01-14');            // Martin Luther King Jr. Day 2028
eq(expectedClose(at('2028-04-17T10:00:00-04:00')), '2028-04-13');            // Good Friday 2028
// Empty input gives null.
eq(missedClose('', Date.now()), null);
eq(missedClose(undefined, Date.now()), null);
// The closure list: valid weekdays, sorted.
const days = [...NYSE_CLOSED];
assert.deepStrictEqual(days, [...days].sort());
for (const d of days) {
  assert.match(d, /^\d{4}-\d{2}-\d{2}$/);
  const wd = new Date(d + 'T12:00:00Z').getUTCDay();
  assert.ok(wd >= 1 && wd <= 5, `${d} is not a weekday`);
}
console.log('freshness tests passed');

// 2029 NYSE closures (ICE calendar of 2026-12-22): the Monday after 1 Jan? 1 Jan 2029 is a Monday, so that day itself.
eq(expectedClose(at('2029-01-02T10:00:00-05:00')), '2028-12-29');
eq(expectedClose(at('2029-07-05T10:00:00-04:00')), '2029-07-03');
eq(expectedClose(at('2029-11-23T22:00:00-05:00')), '2029-11-23');   // early close day still trades
