const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../keep_awake_assets/keep-awake.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));

async function setup(start) {
  const elements = Object.fromEntries(['status', 'last-request', 'toggle', 'ping'].map(id => [id, {dataset: {}}]));
  const requests = [], listeners = {};
  let interval, delay, fail = false, now = Date.parse(start);
  class Clock extends Date {
    constructor(...args) { super(...(args.length ? args : [now])); }
    static now() { return now; }
  }
  const context = {
    document: {getElementById: id => elements[id], addEventListener: (event, fn) => {listeners[event] = fn;}, hidden: false},
    window: {addEventListener: (event, fn) => {listeners[event] = fn;}},
    setInterval: (fn, ms) => {interval = fn; delay = ms; return 1;},
    AbortSignal, Date: Clock, Intl,
    fetch: async (url, options) => {
      requests.push(url);
      assert.equal(options.credentials, 'omit');
      assert.equal(options.cache, 'no-store');
      return {ok: !fail, text: async () => fail ? 'error' : 'OK'};
    }
  };
  vm.runInNewContext(source, context);
  await flush();
  assert.equal(delay, 60000);
  return {elements, requests, listeners, setFail: value => {fail = value;},
    async move(time) {now = Date.parse(time); await interval(); await flush();},
    async advance(minutes) {now += minutes * 60000; await interval(); await flush();}};
}

test('health only, 15 minute checks, manual pause/resume and failure recovery', async () => {
  const h = await setup('2026-12-22T08:00:00+11:00');
  const {elements, requests} = h;
  assert.deepEqual(requests, ['/health']);
  assert.equal(elements.status.dataset.state, 'ok');
  await h.advance(14);
  assert.equal(requests.length, 1);
  await h.advance(1);
  assert.equal(requests.length, 2);
  elements.toggle.onclick();
  assert.equal(elements.status.textContent, 'Paused manually');
  await h.advance(30);
  await elements.ping.onclick();
  assert.equal(requests.length, 2);
  await elements.toggle.onclick();
  assert.equal(requests.length, 3);
  h.setFail(true);
  await elements.ping.onclick();
  assert.equal(elements.status.dataset.state, 'error');
  h.setFail(false);
  await h.advance(15);
  assert.equal(elements.status.dataset.state, 'ok');
  assert.deepEqual(requests, Array(5).fill('/health'));
});

test('Melbourne daylight time: all requests stop at 20:00 and resume at 08:00', async () => {
  const h = await setup('2026-12-22T19:45:00+11:00');
  const {elements, requests, listeners} = h;
  assert.equal(requests.length, 1);
  await h.move('2026-12-22T20:00:00+11:00');
  assert.equal(elements.status.dataset.state, 'night');
  assert.equal(elements.ping.disabled, true);
  await elements.ping.onclick();
  await listeners.focus();
  await listeners.visibilitychange();
  await elements.toggle.onclick();
  await elements.toggle.onclick();
  await h.move('2026-12-23T07:59:59+11:00');
  assert.equal(requests.length, 1);
  await h.move('2026-12-23T08:00:00+11:00');
  assert.equal(requests.length, 2);
  assert.equal(elements.status.dataset.state, 'ok');
});

test('standard time, opening overnight, and manual pause across morning', async () => {
  const h = await setup('2026-07-05T23:00:00+10:00');
  assert.equal(h.requests.length, 0);
  assert.equal(h.elements.status.dataset.state, 'night');
  await h.elements.toggle.onclick();
  await h.move('2026-07-06T08:00:00+10:00');
  assert.equal(h.requests.length, 0);
  await h.elements.toggle.onclick();
  assert.equal(h.requests.length, 1);
  await h.move('2026-07-06T20:00:00+10:00');
  assert.equal(h.requests.length, 1);
});
