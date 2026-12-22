const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../keep_awake_assets/keep-awake.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));
test('health only, 15 minute checks, pause/resume and failure recovery', async () => {
  const elements = Object.fromEntries(['status', 'last-request', 'toggle', 'ping'].map(id => [id, {dataset: {}}]));
  const requests = [];
  const listeners = {};
  let interval, delay, fail = false, now = 0;
  class Clock extends Date { static now() { return now; } }
  const context = {
    document: {getElementById: id => elements[id], addEventListener: (event, fn) => {listeners[event] = fn;}, hidden: false},
    window: {addEventListener: (event, fn) => {listeners[event] = fn;}},
    setInterval: (fn, ms) => {interval = fn; delay = ms; return 1;},
    AbortSignal, Date: Clock,
    fetch: async (url, options) => {
      requests.push(url);
      assert.equal(options.credentials, 'omit');
      assert.equal(options.cache, 'no-store');
      return {ok: !fail, text: async () => fail ? 'error' : 'OK'};
    }
  };
  vm.runInNewContext(source, context);
  await flush();
  assert.deepEqual(requests, ['/health']);
  assert.equal(elements.status.dataset.state, 'ok');
  assert.equal(delay, 15 * 60 * 1000);
  now += delay;
  await interval();
  assert.equal(requests.length, 2);
  elements.toggle.onclick();
  assert.equal(elements.status.textContent, 'Paused');
  await interval();
  await elements.ping.onclick();
  assert.equal(requests.length, 2);
  elements.toggle.onclick();
  await flush();
  assert.equal(requests.length, 3);
  fail = true;
  await elements.ping.onclick();
  assert.equal(elements.status.dataset.state, 'error');
  fail = false;
  now += delay;
  await interval();
  assert.equal(elements.status.dataset.state, 'ok');
  assert.deepEqual(requests, Array(5).fill('/health'));
});
