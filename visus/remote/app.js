'use strict';

const $ = selector => document.querySelector(selector);
const storageKey = 'visus.remote.token';
const missingApp = 'App not installed. Check Settings → Applications.';
const missingReply = '{"error": "App not installed. Check Settings \\u2192 Applications."}';
let token;
let pairing = false;
let revision = 0;
let checking = false;
let hold;
let drag;
let inputSession = 0;
let pendingPicker = null;
let mediaView = null;
let mediaPress = null;
let spaceButton = null;
let connection = 0;

function setMediaView(state) {
  // Only accept the label and its revision together. Never persist this
  // value, infer it from an app name or reuse it after losing contact.
  const view = typeof state?.active === 'string' && typeof state.background === 'string' &&
    typeof state.mediaView === 'string' && /^[0-9a-f]{32}$/.test(state.mediaView) ? state.mediaView : null;
  if (view !== mediaView) mediaPress = spaceButton = null;
  mediaView = view;
  for (const button of document.querySelectorAll('[data-media]')) button.disabled = !mediaView;
}

function message(text, error = false) {
  $('#status').textContent = text;
  $('#status').classList.toggle('error', error);
}

function showControls() {
  $('#pair').hidden = pairing || Boolean(token);
  $('main').hidden = $('#power').hidden = $('#active').hidden = !token;
  $('#device-id').textContent = '';
  $('#device-id').hidden = true;
  renderState({ active: null, volume: null });
  if (!token) {
    $('#text').value = '';
    textOverflow(false);
    $('#options').close();
    $('#sharing').close();
  }
}

function forget() {
  token = null;
  cancelGestures();
  discardPending();
  showControls();
  try { localStorage.removeItem(storageKey); }
  catch { message('Clear browser site data to remove access.', true); return; }
  message('Not paired');
}

async function post(endpoint, body, bearer, background = false) {
  const launch = endpoint === 'action' && body.action === 'app.launch';
  const headers = { 'Content-Type': 'application/json' };
  if (bearer) headers.Authorization = `Bearer ${bearer}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch('/api/v1/' + endpoint, {
      method: 'POST', headers, body: JSON.stringify(body), signal: controller.signal,
      mode: 'same-origin', credentials: 'omit', cache: 'no-store', redirect: 'error'
    });
    if (response.status === 401) {
      if (!bearer) message('Invalid or expired link. Scan a new code on the TV.', true);
      else if (token === bearer) {
        forget();
        message('Access expired or revoked. Pair again.', true);
      }
      return false;
    }
    // Defer launch feedback until sendActions has checked the original
    // connection, pairing and input. Never display arbitrary launch errors.
    if (launch) {
      const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await response.arrayBuffer());
      if (response.status === 400 && text === missingReply) return { launchError: missingApp };
      const result = JSON.parse(text);
      if (response.ok && result && typeof result === 'object' && !Array.isArray(result) && !('error' in result))
        return { result };
      if (result?.error === 'Unsupported or invalid request' || result?.error === 'Operation failed or unavailable')
        return { launchError: result.error };
      return { launchError: 'Request rejected.' };
    }
    const result = await response.json();
    if (!response.ok || result?.error) {
      if (!background) message(typeof result?.error === 'string' ? result.error.slice(0, 160) : 'Request rejected.', true);
      return false;
    }
    return { result };
  } catch {
    if (launch) return { launchError: 'No response. Check your connection to Visus.' };
    if (!background) message('No response. Check your connection to Visus.', true);
    return false;
  } finally {
    clearTimeout(timer);
  }
}

async function pair(code) {
  if (pairing) return;
  if (!/^[\w-]{1,512}$/.test(code)) {
    message('Invalid link. Scan a new code on the TV.', true);
    return;
  }
  // A new link can arrive in a browser with an older valid pairing.
  // Don't let either identity issue controls until the reply settles.
  const previous = token;
  pairing = true;
  token = null;
  interruptInput();
  showControls();
  message('Pairing…');
  const reply = await post('pair', { code });
  pairing = false;
  const key = reply?.result?.token;
  if (typeof key !== 'string' || !/^[\x21-\x7e]+$/.test(key)) {
    token = previous;
    showControls();
    if (reply) message('Invalid pairing response.', true);
    return;
  }
  token = key;
  showControls();
  try {
    localStorage.setItem(storageKey, token);
    message('Paired with Visus');
    refresh();
  } catch {
    message('Paired for this session only. Browser storage unavailable.', true);
  }
}

function isActionResult(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function renderState(state, updatesPlayer = false) {
  if (updatesPlayer || 'active' in state) setMediaView(state);
  if (state.deviceId) {
    $('#device-id').textContent = 'This browser · ' + state.deviceId;
    $('#device-id').hidden = false;
  }
  if ('active' in state) {
    let title = state.active === 'mpv' ? 'Local media' : state.active === '' ? 'Dashboard' : '';
    if (state.active === 'shared-video') title = 'Shared video';
    if (state.active === 'shared-screen') title = 'Live screen';
    for (const app of document.querySelectorAll('[data-app]')) {
      const current = app.dataset.app === state.active;
      app.setAttribute('aria-current', String(current));
      if (current) title = app.textContent;
    }
    $('#active').textContent = !state.active && state.background === 'spotify'
      ? 'Spotify · background' : title;
  }
  if ('volume' in state) {
    const audio = state.volume;
    $('#level').value = audio?.muted ? 0 : audio?.percent ?? 0;
    $('#percent').textContent = audio ? audio.percent + '%' : '—';
    const mute = $('[data-volume=mute]');
    mute.textContent = audio?.muted ? 'Unmute' : 'Mute';
    mute.setAttribute('aria-pressed', String(Boolean(audio?.muted)));
  }
}

// Keep status reads out of the input queue. A late reply must not undo newer feedback.
async function refresh(notice = '') {
  if (!token || pairing || checking || busy || document.hidden) return;
  checking = true;
  const bearer = token, before = revision;
  const reply = await post('action', { action: 'remote.state', data: {} }, bearer, true);
  checking = false;
  if (bearer !== token || before !== revision) {
    if (!mediaView && !busy && navigator.onLine) refresh();
    return;
  }
  if (!reply || !isActionResult(reply.result)) {
    renderState({ active: null, volume: null });
    message(reply ? 'TV status unavailable · retrying' : 'TV unreachable · retrying', true);
    return;
  }
  renderState(reply.result, true);
  if (!mediaView) message('Update the TV and reload for playback controls.', true);
  else if (typeof notice === 'string' && notice) message(notice, true);
  else message(reply.result.confirmPower ? 'Confirm with F12 on the TV keyboard.' : 'Connected');
}

// Keep gesture and key order, coalesce motion under load and discard stale input.
const pending = [];
let busy = false;
const sendText = $('#keyboard button');
let textWaiting = false;
let textBlocked = false;
function updateSend() {
  sendText.disabled = textWaiting || textBlocked;
  sendText.textContent = textWaiting ? 'Sending' : 'Send';
}

function textPending(waiting) {
  textWaiting = waiting;
  updateSend();
}

function discardPending() {
  // An in-flight text is no longer in the queue. Keep it reserved until
  // its own request settles, even if blur drops everything behind it.
  if (pending.some(item => item.action === 'input.text')) textPending(false);
  pending.length = 0;
}

// Wall time may be adjusted; the browser's elapsed clock may pause in sleep.
// Neither alone is enough. Never fall back to just one on a bad reading.
function inputClocks() {
  try {
    const time = Date.now(), elapsed = performance.now();
    if (Number.isFinite(time) && time >= 0 && Number.isFinite(elapsed) && elapsed >= 0)
      return { time, elapsed };
  } catch { /* Treat unavailable clocks as stale input. */ }
  return null;
}

function freshInput(start) {
  const now = inputClocks();
  if (!start || !now) return false;
  const wallAge = now.time - start.time, elapsedAge = now.elapsed - start.elapsed;
  return wallAge >= 0 && wallAge <= 2000 && elapsedAge >= 0 && elapsedAge <= 2000;
}

function action(action, data = {}, onSuccess) {
  if (!token || pairing) return;
  if (action === 'input.text' && sendText.disabled) return;
  if (!navigator.onLine && action !== 'remote.state') {
    message('Offline · controls need a connection', true);
    return;
  }
  revision++;
  const last = pending.at(-1);
  if (action === 'input.pointer' && 'dx' in data && last?.action === action && 'dx' in last.data) {
    last.data.dx += data.dx;
    last.data.dy += data.dy;
    return;
  }
  if (pending.length >= 16) {
    message('Visus is busy. Please wait.', true);
    return;
  }
  if ((action === 'app.launch' || (action === 'input.key' && data.key === 'Home')) &&
      $('#status').textContent === missingApp) message('');
  pending.push({ action, data, onSuccess, start: inputClocks(), revision });
  if (action === 'input.text') textPending(true);
  if (!busy) sendActions();
}

async function sendActions() {
  busy = true;
  let checkMedia = false, notice = '';
  while (pending.length) {
    const { action, data, onSuccess, start, revision: requested } = pending.shift();
    if (!freshInput(start)) {
      if (action === 'input.text') textPending(false);
      message('Slow connection. Input dropped.', true);
      continue;
    }
    if (action === 'remote.media' && (!mediaView || data.mediaView !== mediaView)) {
      notice = 'Controls changed. Check the TV and tap again.';
      checkMedia = true;
      continue;
    }
    const bearer = token, before = connection;
    const reply = await post('action', { action, data }, bearer);
    if (action === 'input.text') textPending(false);
    if (token !== bearer) continue;
    const updatesPlayer = action === 'remote.media' || action === 'remote.state' ||
      action === 'app.launch' || action === 'power' || (action === 'input.key' && data.key === 'Home');
    if (before !== connection && updatesPlayer) {
      checkMedia = true;
      continue;
    }
    // Text replies acknowledge Core's input command, never player state
    // or what the focused application actually displayed.
    const invalidText = action === 'input.text' && reply && reply.result?.ok !== true;
    // A JSON value can parse successfully but still be unusable. Stop the
    // queue before rendering: we don't know whether the command took effect.
    const invalidResult = reply && !reply.launchError && !isActionResult(reply.result);
    if (!reply || reply.launchError || invalidText || invalidResult) {
      if (invalidText) message('Text result unknown. Check the TV before sending again.', true);
      else if (invalidResult) {
        notice = 'Result unknown. Check the TV before trying again.';
        message(notice, true);
      }
      if (updatesPlayer) {
        setMediaView(null);
        checkMedia = true;
        if (reply?.launchError) {
          notice = requested === revision ? reply.launchError : '';
          if (notice) message(notice, true);
        } else notice = $('#status').textContent;
      }
      cancelGestures();
      discardPending();
      break;
    }
    if (action === 'input.text') {
      message('Connected');
      onSuccess?.();
      continue;
    }
    if (action === 'volume.control') renderState({ volume: reply.result });
    else renderState(reply.result, updatesPlayer);
    if (!mediaView && action !== 'remote.state' && (updatesPlayer || 'active' in reply.result)) checkMedia = true;
    if (action === 'power' || reply.result.confirmPower) message('Confirm with F12 on the TV keyboard.');
    else message(reply.result.seekHint || 'Connected');
    onSuccess?.();
  }
  busy = false;
  if (checkMedia && navigator.onLine) refresh(notice);
}

function panel(id) {
  cancelGestures();
  for (const button of document.querySelectorAll('[data-panel]')) {
    const selected = id === button.dataset.panel;
    button.setAttribute('aria-pressed', String(selected));
    $('#' + button.dataset.panel).hidden = !selected;
  }
}

// A status read can finish under a finger. Remember the original control,
// but wait for the click so moving off the button still cancels the tap.
document.addEventListener('pointerdown', event => {
  const button = event.target.closest('button[data-media]');
  mediaPress = event.isPrimary && event.button === 0 && mediaView ? button : null;
});
document.addEventListener('pointercancel', () => { mediaPress = null; });
// Space activates a native button on release. Cancel just that default
// action if the original press was interrupted, not assistive clicks.
for (const button of document.querySelectorAll('[data-media]')) {
  button.onkeydown = event => {
    if (event.key === 'Enter' && event.repeat) event.preventDefault();
    if (event.key === ' ' && !event.repeat) spaceButton = button;
  };
  button.onkeyup = event => {
    if (event.key !== ' ') return;
    if (spaceButton !== button) event.preventDefault();
    spaceButton = null;
  };
}
// OK and Touch & type's Enter send Return; the touchpad sends a click.
// Each Back is a separate key on the TV, even when the browser repeats Enter.
// App buttons can stay focused while waiting for a launch or after failure.
// Block only the browser's repeated activation, not fresh or assistive clicks.
for (const button of document.querySelectorAll('button[data-key=Return], button[data-key=Back], #pad, button[data-app]')) {
  button.onkeydown = event => {
    if (event.key === 'Enter' && event.repeat) event.preventDefault();
  };
}
document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button || !token) return;
  const d = button.dataset;
  if (d.panel) panel(d.panel);
  if (d.key === 'Home' || d.key === 'Menu') panel('remote');
  if (d.key) action('input.key', { key: d.key });
  if (d.volume) action('volume.control', { command: d.volume });
  if (d.media && mediaView) {
    const press = mediaPress;
    mediaPress = null;
    // Keyboard and assistive activation have no preceding pointer press.
    if (!event.detail || press === button) action('remote.media', { command: d.media, mediaView });
    else message('Controls changed. Check the TV and tap again.', true);
  }
  if (d.app) action('app.launch', { id: d.app }, () => panel('remote'));
  if (d.power) {
    $('#options').close();
    action('power', { command: d.power });
  }
});
$('#power').onclick = () => {
  cancelGestures();
  $('#options').showModal();
};
$('#cancel').onclick = () => $('#options').close();
$('#check').onclick = () => action('remote.state');
$('#forget').onclick = () => {
  cancelGestures();
  if (confirm('Forget access in this browser? To revoke access, use the TV’s revoke control too.')) forget();
};
let draftRevision = 0;
const textWarning = document.createElement('div');
textWarning.id = 'text-limit';
textWarning.setAttribute('role', 'alert');
$('#keyboard').after(textWarning);
$('#text').setAttribute('aria-describedby', textWarning.id + ' text-help');

function textOverflow(blocked) {
  if (blocked === textBlocked) return;
  textBlocked = blocked;
  textWarning.textContent = blocked ? 'Too long. Nothing added. Edit the text before sending.' : '';
  $('#text').setAttribute('aria-invalid', String(blocked));
  updateSend();
}

$('#text').addEventListener('beforeinput', event => {
  if (!event.cancelable || event.isComposing || typeof event.data !== 'string') return;
  // Only count the supplied paste text. Line breaks may be normalized
  // before insertion into a single-line field.
  const singleLinePaste = event.inputType === 'insertFromPaste' &&
    !/[\r\n\v\f\u0085\u2028\u2029]/.test(event.data);
  if (event.inputType !== 'insertText' && !singleLinePaste) return;
  // Native maxlength can silently keep only a prefix, or emit no input
  // event at all. The selection and string lengths both use UTF-16 units.
  const field = event.currentTarget;
  const replaced = field.selectionEnd - field.selectionStart;
  if (field.value.length - replaced + event.data.length > field.maxLength) {
    event.preventDefault();
    draftRevision++; // A late reply must not erase the draft being corrected.
    textOverflow(true);
  }
});
$('#text').addEventListener('input', () => {
  draftRevision++;
  textOverflow(false);
});
$('#keyboard').onkeydown = event => {
  // A held Enter can outlast the response, even after Send is enabled again.
  if (event.key === 'Enter' && event.repeat && !event.isComposing) event.preventDefault();
};
$('#keyboard').onsubmit = event => {
  event.preventDefault();
  const text = $('#text').value;
  const submitted = draftRevision;
  if (text) action('input.text', { text }, () => {
    if (draftRevision === submitted && $('#text').value === text) $('#text').value = '';
  });
};

// Repeat only directions and volume steps. Never queue a backlog on a slow link.
function stopHold() {
  if (!hold) return;
  clearTimeout(hold.timer);
  hold = null;
}
for (const button of document.querySelectorAll('#remote button:not(.accent), [data-volume=up], [data-volume=down]')) {
  button.onpointerdown = event => {
    if (!token || !navigator.onLine || !event.isPrimary || event.button !== 0) return;
    stopHold();
    button.setPointerCapture(event.pointerId);
    const key = button.dataset.key;
    const press = () => key ? action('input.key', { key }) : action('volume.control', { command: button.dataset.volume });
    press();
    const repeat = () => {
      if (!busy && !document.hidden) press();
      hold.timer = setTimeout(repeat, 170);
    };
    hold = { id: event.pointerId, timer: setTimeout(repeat, 425) };
  };
  button.onpointerup = button.onpointercancel = button.onlostpointercapture = event => {
    if (hold?.id === event.pointerId) stopHold();
  };
  // Pointer presses already fired above. Keep keyboard and screen-reader clicks.
  button.onclick = event => { if (event.detail) event.stopPropagation(); };
  button.oncontextmenu = event => event.preventDefault();
}
function cancelGestures(keepPicker = false) {
  mediaPress = spaceButton = null;
  // An interrupted desktop file check must not open a dialog afterward.
  inputSession++;
  if (!keepPicker) pendingPicker = null;
  stopHold();
  drag = null;
}
function interruptInput(keepPicker = false) {
  connection++;
  revision++;
  setMediaView(null);
  cancelGestures(keepPicker);
  discardPending();
}
// A native file picker can itself hide or blur the browser.
window.addEventListener('blur', () => interruptInput(true));
window.addEventListener('focus', () => { if (!mediaView) refresh(); });
document.addEventListener('visibilitychange', () => {
  if (document.hidden) interruptInput(true);
  else refresh();
});
window.addEventListener('online', refresh);
window.addEventListener('offline', () => {
  interruptInput();
  if (token) message('Offline · controls need a connection', true);
});
const pad = $('#pad');
pad.onpointerdown = event => {
  if (!token || pairing || !navigator.onLine || !event.isPrimary || event.button !== 0) return;
  pad.setPointerCapture(event.pointerId);
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: false };
};
pad.onpointermove = event => {
  if (event.pointerId !== drag?.id) return;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (!drag.moved && Math.hypot(dx, dy) < 5) return;
  drag.moved = true;
  drag.x = event.clientX;
  drag.y = event.clientY;
  action('input.pointer', { dx: Math.round(dx * 3), dy: Math.round(dy * 3) });
};
pad.onpointerup = event => {
  if (event.pointerId !== drag?.id) return;
  if (!drag.moved) action('input.pointer', { click: true });
  drag = null;
};
pad.onpointercancel = pad.onlostpointercapture = event => {
  if (event.pointerId === drag?.id) drag = null;
};
pad.onclick = event => { if (!event.detail) action('input.pointer', { click: true }); };

function start() {
  const fragment = location.hash;
  if (fragment) history.replaceState(null, '', '/');
  if (location.protocol !== 'https:' || !window.isSecureContext || window !== window.top) {
    message('Open the trusted HTTPS address directly to pair.', true);
    return;
  }
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  $('#pairing').onsubmit = event => {
    event.preventDefault();
    const link = $('#code').value.trim();
    $('#code').value = '';
    const prefix = location.origin + '/#pair=';
    pair(link.startsWith(prefix) ? link.slice(prefix.length) : '');
  };
  try { token = localStorage.getItem(storageKey); } catch { token = null; }
  showControls();
  if (fragment.startsWith('#pair=')) pair(fragment.slice(6));
  else if (token) refresh();
  else message('Not paired');
  setInterval(refresh, 5000);
}
start();
