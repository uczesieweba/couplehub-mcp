const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../keep_awake_assets/keep-awake.js'), 'utf8');
const TED = 'https://ted-mcp-43yo.onrender.com/health';
const HUB = '/health';
const flush = () => new Promise(resolve => setImmediate(resolve));

async function setup(start, storage = new Map()) {
  let now = Date.parse(start), timer;
  const requests = [], listeners = {}, fields = {}, responses = new Map();
  const random = [0, 0.999999];
  class Clock extends Date {
    static now() { return now; }
  }
  vm.runInNewContext(source, {
    document: {
      getElementById: id => fields[id] ??= {dataset:{}},
      addEventListener: (event, fn) => { listeners[event] = fn; },
    },
    window: {addEventListener: (event, fn) => { listeners[event] = fn; }},
    navigator: {
      locks: {request: async (_name, _opts, cb) => cb({})},
      clipboard: {writeText: async value => {fields.clipboard = value;}}
    },
    localStorage: {getItem: key => storage.get(key) ?? null, setItem: (key,val) => storage.set(key,val)},
    Math: {random: () => random.shift() ?? 0.5, floor: Math.floor, max: Math.max, min: Math.min},
    setTimeout: fn => { timer = fn; }, clearTimeout: () => {},
    AbortSignal, Date: Clock, Intl, URL, location:{origin:'https://couplehub-mcp.onrender.com'},
    fetch: async (url, options) => {
      requests.push({url, options, now});
      if (responses.has(url)) return responses.get(url)();
      return url === TED ? Response.json({status:'ok'}) : new Response('OK');
    }
  });
  await flush();
  return {
    fields, requests, responses, listeners,
    urls: () => requests.map(r => r.url),
    async move(value) { now = Date.parse(value); timer(); await flush(); },
    async advance(seconds) { now += seconds * 1000; timer(); await flush(); }
  };
}

test('only credential-free health endpoints, fresh 12–14 min intervals per service', async () => {
  const h = await setup('2027-01-02T08:00:00+11:00');
  assert.deepEqual(h.urls(), [TED, HUB]);
  for (const {options} of h.requests) {
    assert.equal(options.credentials, 'omit');
    assert.equal(options.cache, 'no-store');
    assert.equal(options.redirect, 'error');
    assert.equal(options.referrerPolicy, 'no-referrer');
  }
  assert.equal(h.fields['ted-next'].textContent,'08:12:00');
  assert.equal(h.fields['hub-next'].textContent,'08:14:00');
  await h.advance(719);
  assert.equal(h.requests.length, 2);
  await h.advance(1);
  assert.deepEqual(h.urls(), [TED, HUB, TED]);
  assert.equal(h.fields['ted-next'].textContent,'08:25:00');
  await h.advance(120);
  assert.deepEqual(h.urls(), [TED, HUB, TED, HUB]);
  assert.equal(h.fields['hub-next'].textContent,'08:27:00');
});

for (const [date,offset] of [['2027-01-03','+11:00'], ['2027-07-03','+10:00']]) {
  test('midnight to 06:00 Melbourne blocks every kind of check ' + offset, async () => {
    const h = await setup(date+'T00:00:00'+offset);
    assert.equal(h.fields.mode.textContent,'Overnight pause');
    assert.ok(h.fields.ping.disabled);
    h.fields.ping.onclick();
    h.listeners.focus();
    h.listeners.visibilitychange();
    h.fields.toggle.onclick();
    h.fields.toggle.onclick();
    await h.move(date+'T05:59:59'+offset);
    assert.deepEqual(h.urls(), []);
    await h.advance(1);
    assert.deepEqual(h.urls(), [TED,HUB]);
    await h.move(date+'T23:59:59'+offset);
    assert.equal(h.fields['hub-next'].textContent,'06:00');
    await h.advance(1);
    await h.advance(3600);
    assert.equal(h.fields.ping.disabled, true);
    assert.deepEqual(h.urls(), [TED,HUB,TED,HUB]);
  });
}

test('manual pause persists through reload and morning, no duplicate catch-up checks', async () => {
  const storage = new Map();
  const h = await setup('2026-12-31T22:00:00+11:00',storage);
  const duplicate = await setup('2026-12-31T22:01:00+11:00',storage);
  assert.deepEqual(duplicate.urls(), []);
  h.fields.toggle.onclick();
  const next = await setup('2027-01-01T06:30:00+11:00',storage);
  assert.equal(next.fields.mode.textContent, 'Paused');
  next.fields.ping.onclick();
  await next.advance(3600);
  assert.deepEqual(next.urls(), []);
  next.fields.toggle.onclick();
  await flush();
  assert.deepEqual(next.urls(), [TED,HUB]);
  await next.advance(4*3600);
  next.listeners.focus();
  next.listeners.visibilitychange();
  next.listeners.pageshow();
  await flush();
  assert.deepEqual(next.urls(), [TED,HUB,TED,HUB]);
});

test('429 honours retry-after for one service across manual checks and reloads', async () => {
  const storage = new Map();
  const h = await setup('2027-01-08T08:00:00+11:00',storage);
  h.responses.set(TED, () => new Response('Busy', {status:429, headers:{'Retry-After':'1800'}}));
  await h.advance(720);
  assert.equal(h.fields['ted-status'].textContent, 'Rate limited (429)');
  assert.equal(h.fields['ted-next'].textContent, '08:42:00');
  assert.equal(h.fields['ted-last'].textContent, '08:00:00');
  const next = await setup('2027-01-08T08:15:00+11:00',storage);
  next.fields.ping.onclick();
  await flush();
  assert.deepEqual(next.urls(), [HUB,HUB]);
  await next.move('2027-01-08T08:42:00+11:00');
  assert.equal(next.fields['ted-status'].textContent, 'Responding');
  assert.deepEqual(next.urls(), [HUB,HUB,TED,HUB]);
});

test('HTTP date, missing Retry-After, and a cold-start failure do not cause retry loops', async () => {
  const h = await setup('2027-01-08T10:59:00Z');
  h.responses.set(TED, () => new Response('Busy', {status:429, headers:{'Retry-After':'Fri, 08 Jan 2027 11:30:00 GMT'}}));
  h.responses.set(HUB, () => new Response('Busy', {status:429}));
  h.fields.ping.onclick();
  await flush();
  assert.equal(h.fields['ted-next'].textContent,'22:30:00');
  assert.equal(h.fields.ping.disabled, true);
  h.responses.clear();
  h.responses.set(HUB, () => { throw new TypeError('unreachable'); });
  await h.advance(780);
  assert.equal(h.fields['hub-status'].textContent,'No response');
  h.listeners.focus();
  await flush();
  assert.deepEqual(h.urls(), [TED,HUB,TED,HUB,HUB]);
  h.responses.clear();
  await h.advance(780);
  assert.equal(h.fields['hub-status'].textContent,'Responding');
});

test('a slow or invalid response cannot overlap requests or claim a healthy result', async () => {
  const h = await setup('2027-01-08T07:00:00+11:00');
  let complete;
  h.responses.set(TED, () => new Promise(resolve => {complete=resolve;}));
  h.responses.set(HUB, () => new Response('<html>Starting</html>', {headers:{'content-type':'text/html'}}));
  await h.advance(840);
  assert.equal(h.fields['hub-status'].textContent, 'HTTP 200 · HTML page');
  h.listeners.focus();
  h.fields.ping.onclick();
  await h.advance(50);
  assert.deepEqual(h.urls(),[TED,HUB,TED,HUB]);
  complete(new Response('Try again later', {status:503}));
  await flush();
  assert.equal(h.fields['ted-status'].textContent,'HTTP 503');
  assert.equal(h.fields['ted-last'].textContent,'07:00:00');
});

test('details include the actual response and timing, no extra calls or secrets in storage', async () => {
  const storage = new Map();
  const h = await setup('2027-01-01T20:24:00Z',storage);
  const html = '<html><title>Starting</title><script>throw 123</script></html>';
  h.responses.set(HUB, () => new Response(html, {headers:{
    'content-type':'text/html', 'rndr-id':'example-123', 'set-cookie':'sensitive',
    'authorization':'secret', 'x-private-key':'confidential'
  }}));
  h.responses.set(TED, () => new Response('bad json', {headers:{'content-type':'application/json'}}));
  h.fields.ping.onclick();
  await flush();
  const report = h.fields['hub-report'].textContent;
  assert.equal(h.fields['hub-details'].open, true);
  assert.match(report, /HTTP 200 · HTML page/);
  assert.match(report, /GET https:\/\/couplehub-mcp\.onrender\.com\/health/);
  assert.match(report, /2027-01-01T20:24:00.000Z \(07:24:00 Melbourne\)/);
  assert.match(report, /Duration 0 ms/);
  assert.match(report, /Expected plain text "OK"/);
  assert.match(report, /rndr-id: example-123/);
  assert.ok(report.includes(html));
  assert.doesNotMatch(report, /sensitive|confidential|secret/);
  assert.equal(h.fields['ted-status'].textContent, 'HTTP 200 · Invalid JSON');
  assert.match(h.fields['ted-report'].textContent, /bad json/);
  assert.doesNotMatch([...storage.values()].join(' '), /example-123|<html>|bad json/);
  await h.fields['hub-copy'].onclick();
  assert.equal(h.fields.clipboard, report);
  assert.equal(h.requests.length,4);
  h.responses.clear();
  await h.advance(840);
  assert.equal(h.fields['hub-status'].textContent,'Responding');
  assert.equal(h.fields['hub-details'].open,false);
  assert.match(h.fields['hub-report'].textContent,/Response body\n"OK"/);
  assert.ok(h.fields['hub-report'].textContent.endsWith(report));
});

test('distinguish empty, wrong, rate-limited, and inaccessible responses', async () => {
  const h = await setup('2027-01-02T08:00:00+11:00');
  h.responses.set(HUB, () => new Response(null,{status:204}));
  h.responses.set(TED, () => Response.json({status:'failed'}));
  await h.advance(840);
  assert.equal(h.fields['hub-status'].textContent,'HTTP 204 · Empty body');
  assert.match(h.fields['hub-report'].textContent,/Response body\n""/);
  assert.equal(h.fields['ted-status'].textContent,'HTTP 200 · Status mismatch');
  assert.ok(h.fields['ted-report'].textContent.includes('Response body\n{"status":"failed"}'));
  h.responses.set(HUB, () => new Response('Busy\n'));
  h.responses.set(TED, () => {throw new DOMException('Timed out','TimeoutError');});
  await h.advance(840);
  assert.equal(h.fields['hub-status'].textContent,'HTTP 200 · Text mismatch');
  assert.ok(h.fields['hub-report'].textContent.includes('"Busy\\n"'));
  assert.match(h.fields['ted-report'].textContent,/90-second timeout expired/);
  assert.match(h.fields['ted-report'].textContent,/No HTTP status/);
  h.responses.set(HUB, () => new Response('Too many requests',{status:429,headers:{'Retry-After':'1800'}}));
  h.responses.set(TED, () => new Response('x'.repeat(80000), {status:502}));
  await h.advance(840);
  assert.match(h.fields['hub-report'].textContent,/retry-after: 1800/);
  assert.match(h.fields['hub-report'].textContent,/Too many requests/);
  assert.match(h.fields['ted-report'].textContent,/Showing the first 65536 of 80000/);
});

test('old shared summaries cannot be mistaken for a captured body on reload', async () => {
  const h = await setup('2027-01-01T20:24:00Z',new Map([
    ['keep-awake-v2:hub', JSON.stringify({next: Date.parse('2027-01-01T20:37:00Z'), result:'Unexpected response'})]
  ]));
  assert.equal(h.fields['hub-status'].textContent,'Earlier check failed');
  assert.equal(h.fields['hub-details'].hidden,true);
  assert.match(h.fields['hub-reason'].textContent,/Check now/);
  h.fields.ping.onclick();
  await flush();
  assert.equal(h.fields['hub-details'].hidden,false);
  assert.equal(h.fields['hub-reason'].hidden,true);
});
