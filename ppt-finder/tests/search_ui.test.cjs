// Run with node --test tests/search_ui.test.cjs. No browser or network required.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {setImmediate: tick} = require('node:timers/promises');

class Element {
  constructor() {
    this.dataset = {}; this.style = {setProperty(key, value) { this[key] = value; }};
    this.children = []; this.value = '';
    this.classList = new Set();
    this.classList.remove = name => this.classList.delete(name);
    this.classList.toggle = (name, on) => on ? this.classList.add(name) : this.classList.delete(name);
    this.classList.contains = name => this.classList.has(name);
  }
  addEventListener(name, callback) { this[name] = callback; }
  closest() { return this; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  querySelector(selector) {
    if (this.classList.has(selector.slice(1))) return this;
    return this.children.map(node => node.querySelector(selector)).find(Boolean);
  }
  setAttribute(name, value) { this[name] = value; }
  scrollIntoView() {}
  focus() {}
}

function operator() {
  const elements = {}, get = id => elements[id] ??= new Element();
  const input = get('search-input'), list = get('local-results-list');
  const document = Object.assign(new Element(), {
    body: {dataset: {comEnabled: 'true'}, classList: new Element().classList},
    getElementById: get, createElement: () => new Element(),
    querySelectorAll: () => list.children.filter(item => item.className === 'card')
  });
  const requests = [];
  const reply = data => ({ok: true, json: async () => data});
  const fetch = async (url, options) => {
    if (['/api/status', '/api/remote/status', '/api/bible/versions'].includes(url)) return reply([]);
    // Let stale responses finish to exercise the handler even after an abort.
    return new Promise(resolve => requests.push({url, options, finish: data => resolve(reply(data))}));
  };
  class DOMParser { parseFromString() { return {body: {childNodes: []}}; } }
  const window = {matchMedia: () => new Element()};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../static/js/main.js'), 'utf8'), {
    document, Element, window, fetch, Headers, AbortController, URLSearchParams, DOMParser,
    setInterval() {}, setTimeout: (callback, ms) => setTimeout(callback, ms).unref(), clearTimeout
  });
  const key = (key, repeat = false) => document.keydown({target: input, key, repeat, preventDefault() {}});
  const type = value => { input.value = value; input.input(); };
  return {get, list, requests, key, type};
}

test('only submit starts search; changing text invalidates both selection and late results', async () => {
  const {get, list, requests, key, type} = operator();
  for (const prefix of ['c', 'câ', 'cân', 'cânt']) type(prefix);
  await new Promise(resolve => setTimeout(resolve, 250));
  assert.equal(requests.length, 0);
  key('Enter'); key('Enter');
  assert.deepEqual(requests.map(r => r.url), ['/api/search?q=c%C3%A2nt']);
  type('cer');
  assert.ok(requests[0].options.signal.aborted);
  get('search-submit-btn').click();
  requests[1].finish({results: [{title: 'Cer', path: 'a.ppt'}, {title: 'Cer 2', path: 'b.ppt'}]});
  requests[0].finish({results: [{title: 'Stale'}]});
  await tick();
  assert.equal(list.children[0].children[0].children[0].textContent, 'Cer');
  assert.equal(list.children[0].children[0].children.length, 1);
  assert.equal(requests.length, 4);
  get('bible-version-select').value = 'eng-kjv';
  get('bible-version-select').change();
  assert.equal(requests.length, 5);
  assert.equal(requests[4].url, '/api/bible/search?q=cer&version=eng-kjv');
  key('Enter', true);
  assert.equal(requests.length, 5);
  key('ArrowDown'); key('Enter');
  assert.equal(requests[5].url, '/api/open');
  assert.equal(JSON.parse(requests[5].options.body).path, 'b.ppt');
  type('alt');
  assert.equal(list.children[0].className, 'empty-state');
  key('Enter');
  assert.equal(requests[6].url, '/api/search?q=alt');
  get('search-clear-btn').click();
  assert.ok(requests[6].options.signal.aborted);
  assert.equal(get('search-input').value, '');
});

test('local songs show their immediate folder and drive without changing the opened path', async () => {
  const {requests, type, key, list} = operator();
  const paths = [
    'D:\\Cântări Comun\\Cer.ppt',
    'E:\\BetelArad\\Cântări Comun\\Cer.pptx',
    'e:/betelarad/Cântări Comun/Cer 2.pptx',
    '\\\\server\\share\\Cor & Orchestră\\Cer.ppt',
    '/library/Voce/Cer.pptx',
    'D:\\Cer.ppt'
  ];
  type('cer'); key('Enter');
  requests[0].finish({results: paths.map(path => ({title: 'Cer', path}))});
  await tick();
  const badges = list.children.map((card, i) => {
    const [heading, , fullPath] = card.children;
    const [title, badge] = heading.children;
    assert.equal(title.textContent, 'Cer');
    assert.equal(badge.className, 'result-folder');
    assert.equal(badge.translate, false);
    assert.equal(badge.title, paths[i]);
    assert.equal(fullPath.textContent, paths[i]);
    return badge;
  });
  assert.deepEqual(badges.map(b => b.textContent), [
    'Cântări Comun', 'Cântări Comun', 'Cântări Comun', 'Cor & Orchestră', 'Voce', 'D:'
  ]);
  assert.deepEqual(badges.map(b => b.dataset.drive), ['D:', 'E:', 'e:', undefined, undefined, undefined]);
  assert.notEqual(badges[0].style['--folder-hue'], badges[1].style['--folder-hue']);
  assert.equal(badges[1].style['--folder-hue'], badges[2].style['--folder-hue']);
  key('ArrowDown'); key('Enter');
  assert.equal(requests[3].url, '/api/open');
  assert.equal(JSON.parse(requests[3].options.body).path, paths[1]);
});

test('Bible scores preserve ranked order and stay out of the selected chapter', async () => {
  const {get, requests, type, key} = operator();
  get('bible-version-select').value = 'ron-rccv';
  type('iubt'); key('Enter');
  requests[0].finish([]);
  await tick();
  const verses = [
    {ref: 'Ioan 3:16', text: 'Fiindcă atât de mult a iubit Dumnezeu lumea…', score: 92},
    {ref: 'Ioan 3:15', text: 'pentru ca oricine crede în El…', score: 71},
    {label: 'Ioan 3:14', text: 'Și, după cum…'}
  ];
  requests.find(r => r.url.startsWith('/api/bible/search?')).finish(verses);
  await tick();
  const cards = get('bible-results-list').children;
  assert.deepEqual(cards.map(c => c.children[0].children[0].textContent), verses.map(v => v.ref || v.label));
  assert.deepEqual(cards.map(c => c.children[0].children[1]?.textContent), ['92% potrivire', '71% potrivire', undefined]);
  assert.deepEqual(cards.map(c => c.children[1].textContent), verses.map(v => v.text));

  const projecting = cards[1].children.at(-1).click();
  assert.equal(requests.at(-1).url, '/api/bible/chapter?ref=Ioan+3%3A15&version=ron-rccv');
  const slides = verses.slice(0, 2).reverse().map(v => ({label: v.ref, text: v.text}));
  requests.at(-1).finish({slides, current_slide_index: 0});
  await tick();
  assert.equal(requests.at(-1).url, '/api/projection/session');
  assert.deepEqual(JSON.parse(requests.at(-1).options.body), {
    title: 'Ioan 3:15', slides, current_slide_index: 0
  });
  requests.at(-1).finish({success: true});
  await tick();
  requests.at(-1).finish({active: false});
  await projecting;
});

test('a concurrent COM open is blocked until the text projection action finishes', async () => {
  const {requests, type, key, list} = operator();
  type('cer'); key('Enter');
  requests[0].finish([{title: 'Cer', path: 'song.ppt'}]);
  await tick();
  const [, project, , com] = list.children[0].children.at(-1).children;
  const projecting = project.click();
  await com.click();
  assert.equal(requests[3].url, '/api/slides/local?path=song.ppt');
  assert.equal(requests.length, 4);
  requests[3].finish([]);
  await projecting;
  com.click();
  assert.equal(requests[4].url, '/api/open');
  assert.equal(JSON.parse(requests[4].options.body).mode, 'powerpoint');
});
