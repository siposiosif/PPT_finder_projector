// Only the local operator can change the install's update preferences.
(() => {
  'use strict';
  if (!['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) return;
  const $ = id => document.getElementById(id);
  const {t} = window.PPT_I18N;
  const settings = $('update-settings'), enabled = $('updates-enabled'), check = $('updates-check');
  const dialog = $('update-dialog'), download = $('update-download');
  const ignore = $('update-ignore'), never = $('update-never'), error = $('update-error');
  let allowed = null, latest = '', busy = false;

  function offerURL(data) {
    if (!data.enabled || data.available !== true || (data.status && data.status !== 'available')) return null;
    const version = /^\d{1,5}(?:\.\d{1,5}){2,3}$/;
    if (![data.current, data.latest].every(v => typeof v === 'string' && version.test(v))) return null;
    const current = data.current.split('.').map(Number), next = data.latest.split('.').map(Number);
    if (Math.max(...current, ...next) > 65535) return null;
    const difference = [0, 1, 2, 3].map(i => (next[i] || 0) - (current[i] || 0)).find(n => n !== 0);
    if (!(difference > 0)) return null;
    let url;
    try { url = new URL(data.url); } catch { return null; }
    if (url.protocol !== 'https:' || url.username || url.password || url.port) return null;
    if (['www.pptfinder.ro', 'www.pptfinder.eu'].includes(url.hostname)) return url;
    if (url.hostname === 'github.com' && url.pathname.startsWith('/siposiosif/PPT_finder_projector/releases/')) return url;
    return null;
  }

  function status(message) {
    $('updates-status').textContent = t(message);
  }
  function setBusy(value) {
    busy = value;
    enabled.disabled = busy || allowed === null;
    check.disabled = busy || allowed === false;
    never.disabled = ignore.disabled = busy;
  }
  function render(data, action) {
    const url = offerURL(data);
    if (url && !action) {
      latest = data.latest;
      $('update-versions').textContent = `PPT Finder ${data.current} → ${latest} · ${url.hostname}`;
      download.href = url.href;
      dialog.hidden = false;
      status('Actualizare disponibilă');
      return;
    }
    dialog.hidden = true;
    download.removeAttribute('href');
    if (!allowed) status('Verificări dezactivate.');
    else if (action?.ignore || data.status === 'ignored') status('Actualizare ignorată până la următoarea pornire.');
    else if (action?.enabled) status('Verificări activate.');
    else if (data.status === 'current') status('Ai cea mai recentă versiune.');
    else status('Verificarea nu este disponibilă acum.');
  }

  async function update(action = null, manual = false) {
    if (busy) return;
    setBusy(true);
    error.hidden = true;
    if (!action) status('Se caută actualizări…');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    try {
      const headers = {'X-PPT-Access-Code': document.body.dataset.accessCode};
      const options = {headers, signal: controller.signal, cache: 'no-store', mode: 'same-origin'};
      if (action) {
        headers['Content-Type'] = 'application/json';
        options.method = 'POST';
        options.body = JSON.stringify(action);
      }
      const response = await fetch('/api/updates' + (manual ? '?check=1' : ''), options);
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (data.success === false || typeof data.enabled !== 'boolean' ||
          (action?.enabled !== undefined && data.enabled !== action.enabled)) throw new Error();
      allowed = data.enabled;
      render(data, action);
    } catch {
      const message = action ? 'Nu am putut salva opțiunea. Încearcă din nou.' : 'Verificarea nu este disponibilă acum.';
      status(message);
      if (action && !dialog.hidden) {
        error.textContent = t(message);
        error.hidden = false;
      }
    } finally {
      clearTimeout(timer);
      enabled.checked = allowed === true;
      setBusy(false);
    }
  }

  settings.hidden = false;
  enabled.addEventListener('change', () => update({enabled: enabled.checked}));
  check.addEventListener('click', () => update(null, true));
  ignore.addEventListener('click', () => update({ignore: latest}));
  never.addEventListener('click', () => update({enabled: false}));
  // Keep the native link activation in the user's click. The app never runs the download.
  download.addEventListener('click', event => {
    if (busy) event.preventDefault();
    else update({ignore: latest});
  });
  // Don't send these keystrokes to the operator's search or projection controls.
  settings.addEventListener('keydown', event => {
    if (event.key !== 'Escape') event.stopPropagation();
  });
  dialog.addEventListener('keydown', event => {
    event.stopPropagation();
    if (event.key === 'Escape') ignore.click();
  });
  update();
})();
