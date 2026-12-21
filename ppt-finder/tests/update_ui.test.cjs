// No external network or DOM library required.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {setImmediate: tick} = require('node:timers/promises');

const script = name => fs.readFileSync(path.join(__dirname, '../static/js/' + name), 'utf8');
const offer = {
  enabled: true, available: true, current: '2026.12.21.9', latest: '2026.12.21.10',
  url: 'https://github.com/siposiosif/PPT_finder_projector/releases/download/2026.12.21.10/PPT-Finder-Setup.exe', status: 'available'
};

function operator(hostname = '127.0.0.1', language = 'ro') {
  const elements = {}, requests = [];
  const get = id => elements[id] ??= {
    hidden: true, addEventListener(name, callback) { this[name] = callback; },
    removeAttribute(name) { delete this[name]; }
  };
  const document = {
    getElementById: get, body: {nodeType: 1, dataset: {accessCode: 'test', language}},
    createTreeWalker: () => ({nextNode() { return null; }})
  };
  const fetch = (url, options) => new Promise(resolve => requests.push({
    url, options, reply: (data, ok = true) => resolve({ok, json: async () => data})
  }));
  const context = vm.createContext({
    document, location: {hostname}, window: {}, Node: {ELEMENT_NODE: 1, TEXT_NODE: 3},
    NodeFilter: {}, MutationObserver: class { observe() {} },
    URL, AbortController, fetch, setTimeout: (f, ms) => setTimeout(f, ms).unref(), clearTimeout
  });
  vm.runInContext(script('i18n.js'), context);
  vm.runInContext(script('updates.js'), context);
  return {requests, get, dialog: get('update-dialog')};
}

test('a later version is offered without navigating or stealing search input', async () => {
  const {requests, get, dialog} = operator('localhost', 'en');
  assert.equal(requests.length, 1);
  assert.equal(requests[0].url, '/api/updates');
  assert.equal(requests[0].options.headers['X-PPT-Access-Code'], 'test');
  assert.equal(dialog.hidden, true);
  requests[0].reply(offer);
  await tick();
  assert.equal(dialog.hidden, false);
  assert.equal(get('updates-status').textContent, 'Update available');
  assert.equal(get('update-download').href, offer.url);
  assert.match(get('update-versions').textContent, /2026\.12\.21\.9 → 2026\.12\.21\.10/);
  assert.equal(requests.length, 1);
  let stopped = false;
  dialog.keydown({key: 'Enter', stopPropagation() { stopped = true; }});
  assert.equal(stopped, true);
  get('update-ignore').click();
  assert.equal(requests[1].options.method, 'POST');
  assert.deepEqual(JSON.parse(requests[1].options.body), {ignore: offer.latest});
  requests[1].reply({enabled: true, status: 'ignored'});
  await tick();
  assert.equal(dialog.hidden, true);
  assert.equal(get('updates-enabled').checked, true);
  get('updates-check').click();
  assert.equal(requests[2].url, '/api/updates?check=1');
  requests[2].reply(offer);
  await tick();
  assert.equal(dialog.hidden, false);
});

test('Never ask again persists, handles failure and can be reversed in Settings', async () => {
  const {requests, get, dialog} = operator();
  requests[0].reply(offer);
  await tick();
  get('update-never').click();
  assert.deepEqual(JSON.parse(requests[1].options.body), {enabled: false});
  requests[1].reply({}, false);
  await tick();
  assert.equal(dialog.hidden, false);
  assert.equal(get('update-error').hidden, false);
  assert.equal(get('updates-enabled').checked, true);
  get('update-never').click();
  requests[2].reply({enabled: false});
  await tick();
  assert.equal(dialog.hidden, true);
  assert.equal(get('updates-check').disabled, true);
  assert.equal(get('updates-enabled').checked, false);
  get('updates-enabled').checked = true;
  get('updates-enabled').change();
  assert.deepEqual(JSON.parse(requests[3].options.body), {enabled: true});
  requests[3].reply({enabled: true});
  await tick();
  assert.equal(get('updates-check').disabled, false);
  assert.equal(requests.length, 4);
});

test('three-part tags point to the installer for the exact advertised release', async () => {
  const {requests, get, dialog} = operator();
  const url = 'https://github.com/siposiosif/PPT_finder_projector/releases/download/2.1.0/PPT-Finder-Setup.exe';
  requests[0].reply({...offer, current: '2.0.0', latest: '2.1.0', url});
  await tick();
  assert.equal(dialog.hidden, false);
  assert.equal(get('update-download').href, url);
});

test('offline, disabled, stale, malformed or untrusted offers never interrupt operators', async () => {
  assert.equal(operator('192.168.1.8').requests.length, 0);
  for (const change of [
    {enabled: false}, {status: 'ignored'}, {status: 'unavailable'}, {available: false},
    {latest: offer.current}, {latest: '2026.12.21.2'}, {current: 'not-a-version'}, {latest: '70000.1.1'},
    {url: 'http://www.pptfinder.eu'}, {url: 'https://www.pptfinder.ro.invalid/'},
    {url: 'https://github.com/someone/else/releases/latest'}, {url: 'javascript:alert(1)'},
    {url: 'https://www.pptfinder.ro/downloads/PPT-Finder-Setup.exe'},
    {url: offer.url.replace(offer.latest, '2.0.0')}, {url: offer.url.replace('Setup.exe', 'Other.exe')},
    {url: offer.url + '?extra=true'},
    {url: 'https://name@www.pptfinder.ro'}, {url: 'https://www.pptfinder.eu:8181'}
  ]) {
    const {requests, get, dialog} = operator();
    requests[0].reply({...offer, ...change});
    await tick();
    assert.equal(dialog.hidden, true, JSON.stringify(change));
    assert.equal(get('update-download').href, undefined);
  }
});
