// lazylist.js: how many rows to build for the part of the page that is near.
const assert = require('node:assert');
require('../../site/static/lazylist.js');
const { need } = globalThis.LazyList;
assert.strictEqual(need(3000, 2000, 40, 500, 40), 0, 'far below: nothing');
assert.strictEqual(need(1900, 2000, 40, 500, 40), 40, 'near: one chunk');
assert.strictEqual(need(-10000, 2000, 40, 500, 40), 301, 'scroll bar dragged down: enough in one go');
assert.strictEqual(need(1900, 2000, 40, 7, 40), 7, 'never more than what is left');
assert.strictEqual(need(1900, 2000, 0, 500, 40), 101, 'no row height yet');
assert.strictEqual(need(0, 2000, 40, 0, 40), 0);
console.log('lazylist: ok');
