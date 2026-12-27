// Exercise the real voice page without a browser, microphone, GPU or network.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {setImmediate: tick} = require('node:timers/promises');

const script = fs.readFileSync(path.join(__dirname, '../app/voice/web/app.js'), 'utf8');
const models = [{id: 'first'}, {id: 'second'}];

function voicePage() {
  const elements = {}, requests = [], timers = new Set();
  const get = selector => elements[selector] ??= {
    value: '', dataset: {}, options: [], paused: true,
    classList: {remove() {}},
    querySelector: child => get(selector + ' ' + child),
    addEventListener(event, handler) { this[event] = handler; },
    replaceChildren(...options) {
      this.options = options;
      this.value = (options.find(o => o.selected) || options[0])?.value;
    }
  };
  let microphoneRequests = 0;
  const page = {
    document: {querySelector: get, createElement: () => ({})},
    window: {
      addEventListener() {}, cancelAnimationFrame() {}, clearInterval() {},
      setTimeout(fn) { timers.add(fn); return fn; }, clearTimeout(fn) { timers.delete(fn); }
    },
    navigator: {mediaDevices: {async getUserMedia() {
      microphoneRequests++;
      throw new Error('No test microphone');
    }}},
    AbortSignal,
    fetch: (url, options) => new Promise(resolve => requests.push({
      url, body: options.body && JSON.parse(options.body),
      reply: (payload, ok = true) => resolve({ok, json: async () => payload})
    }))
  };
  vm.runInNewContext(script, page);
  const take = url => {
    const index = requests.findIndex(request => request.url === url);
    assert.notEqual(index, -1, 'Expected request to ' + url);
    return requests.splice(index, 1)[0];
  };
  const status = async (state, model = 'first') => {
    take('/api/status').reply({service: 'romanian-realtime-asr', state, ready: state === 'ready', model});
    await tick();
  };
  take('/api/settings').reply({settings: {}});
  return {
    get, take, status, requests,
    record: get('#record-button'), picker: get('#model-select'), apply: get('#model-apply-button'),
    install: get('#model-install-input'), message: get('#model-manager-status'),
    poll() {
      assert.equal(timers.size, 1);
      timers.values().next().value();
    },
    async start(state) {
      await status(state);
      take('/api/models').reply({selected: 'first', models, loading: true});
      await tick();
    },
    async tryRecording() {
      const before = microphoneRequests;
      assert.equal(get('#record-button').disabled, false);
      get('#record-button').click();
      assert.equal(get('#model-apply-button').disabled, true);
      await tick();
      assert.equal(microphoneRequests, before + 1);
      assert.equal(get('#model-apply-button').disabled, false);
    }
  };
}

test('live status unlocks a picker opened during startup and supersedes a stale poll', async () => {
  const ui = voicePage();
  await ui.start('loading');
  assert.ok(ui.record.disabled && ui.picker.disabled && ui.apply.disabled);
  ui.poll();
  await ui.status('ready');
  assert.equal(ui.picker.disabled, false);
  assert.equal(ui.apply.disabled, false);
  ui.poll();
  const stale = ui.take('/api/status');
  ui.picker.value = 'second';
  ui.apply.click();
  ui.apply.click();
  assert.ok(ui.record.disabled && ui.apply.disabled && ui.install.disabled);
  const change = ui.take('/api/models/select');
  assert.deepEqual(change.body, {model: 'second'});
  assert.equal(ui.requests.length, 0);
  change.reply({active: 'second'});
  await tick();
  await ui.status('ready', 'second');
  stale.reply({service: 'romanian-realtime-asr', state: 'loading', ready: false});
  await tick();
  assert.equal(ui.get('#model-value').textContent, 'second');
  assert.equal(ui.get('#large-status').textContent, 'În așteptare');
  assert.equal(ui.get('#youtube-form button').disabled, false);
  await ui.tryRecording();
});

test('a failed switch can resume the previous model or retry after a load error', async () => {
  const ui = voicePage();
  await ui.start('ready');
  ui.picker.value = 'second';
  ui.apply.click();
  ui.take('/api/models/select').reply({detail: 'Missing weights'}, false);
  await tick();
  await ui.status('ready');
  assert.equal(ui.message.textContent, 'Missing weights');
  assert.equal(ui.picker.value, 'first');
  await ui.tryRecording();
  ui.poll();
  await ui.status('loading');
  ui.poll();
  await ui.status('error');
  assert.equal(ui.record.disabled, true);
  assert.equal(ui.apply.disabled, false);
  ui.picker.value = 'second';
  ui.apply.click();
  const retry = ui.take('/api/models/select');
  assert.deepEqual(retry.body, {model: 'second'});
  retry.reply({active: 'second'});
  await tick();
  await ui.status('ready', 'second');
  await ui.tryRecording();
});

test('install preserves errors and preselects the returned ID without activating it', async () => {
  const ui = voicePage();
  await ui.start('ready');
  const submit = () => ui.get('#model-install-form').submit({preventDefault() {}});
  ui.install.value = 'https://huggingface.co/example/model';
  submit();
  ui.take('/api/models/install').reply({detail: 'Download failed'}, false);
  await tick();
  assert.equal(ui.message.textContent, 'Download failed');
  assert.equal(ui.install.disabled, false);
  submit();
  const install = ui.take('/api/models/install');
  assert.equal(install.body.model, 'https://huggingface.co/example/model');
  ui.poll();
  await ui.status('ready');
  assert.ok(ui.install.disabled && ui.apply.disabled);
  install.reply({model: 'example/model', models: [...models, {id: 'example/model'}]});
  await tick();
  ui.poll();
  await ui.status('ready');
  assert.equal(ui.install.value, '');
  assert.equal(ui.picker.value, 'example/model');
  assert.equal(ui.get('#model-value').textContent, 'first');
  assert.match(ui.message.textContent, /Folosește modelul/);
  assert.equal(ui.apply.disabled, false);
  assert.equal(ui.requests.length, 0);
});
