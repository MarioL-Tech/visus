// Run from the repository root: python3 -I -B tests/visus_display.py remote
require('node:child_process').execFileSync('python3', ['-I', '-B',
    __dirname + (require('node:path').basename(require('node:path').resolve(__dirname, '../..')) === 'machines'
        ? '/../../../tests/visus_display.py' : '/../../tests/visus_display.py'), '--check']);
// Isolated Chromium session, HTTPS intercepted in memory; no TV or external network.
const { app, BrowserWindow, session } = require('electron');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'visus-remote-'));
app.setPath('userData', tmp);
app.on('quit', () => fs.rmSync(tmp, { recursive: true, force: true }));
const origin = 'https://visus.invalid';
const csp = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; manifest-src 'self'; worker-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'";
const types = { html: 'text/html', js: 'application/javascript', css: 'text/css',
  webmanifest: 'application/manifest+json', png: 'image/png', svg: 'image/svg+xml' };
const calls = [];
let finishPair;
let backgroundReads = false;
let player = {active:'joyn', background:'', mediaView:'1'.repeat(32)};
let partial = false;
let revoked = false;
let cancelStatus = 503;
let photoChecks = [];
let chunks = 0;
let videoBytes = 0;
async function serve(request) {
  const url = new URL(request.url);
  assert.equal(url.origin, origin);
  if (request.method === 'POST') {
    if (url.pathname === '/api/v1/video/chunk') {
      assert.equal(request.headers.get('authorization'), 'Bearer test-token');
      assert.equal(request.headers.get('X-Visus-Video'), 'test-video');
      assert.equal(request.headers.get('X-Visus-Offset'), String(videoBytes));
      const data = await request.arrayBuffer();
      assert.equal(data.byteLength, videoBytes === 0 ? 98304 : 10);
      videoBytes += data.byteLength;
      return Response.json({ offset: videoBytes });
    }
    if (url.pathname === '/api/v1/photo/chunk') {
      chunks++;
      assert.equal(request.headers.get('authorization'), 'Bearer test-token');
      assert.equal(request.headers.get('X-Visus-Photo'), 'test-photo');
      assert.equal(request.headers.get('X-Visus-Offset'), '0');
      assert.deepEqual([...new Uint8Array(await request.arrayBuffer())], [255, 0, 0]);
      return Response.json({ offset: 3, phase: 'showing' });
    }
    calls.push([url.pathname, request.headers.get('authorization'), await request.json()]);
    if (revoked) return new Response('Unauthorized', { status: 401 });
    if (url.pathname === '/api/v1/pair' && calls.at(-1)[2].code === 'delayed') {
      const result = await new Promise(resolve => { finishPair = resolve; });
      if (result === 'expired') return new Response('Expired', {status:401});
      return Response.json({token: result === 'accepted' ? 'replacement-test-token' : ''});
    }
    if (url.pathname === '/api/v1/pair') return Response.json({ token: 'test-token' });
    if (url.pathname === '/api/v1/video/offer') return Response.json({ id: 'test-video', chunk: 98304 });
    if (url.pathname === '/api/v1/video/status') return Response.json({ phase: 'receiving' });
    if (url.pathname === '/api/v1/photo/offer') return Response.json({ id: 'test-photo', chunk: 98304 });
    if (url.pathname === '/api/v1/photo/cancel') return new Response('{}', { status: cancelStatus });
    if (url.pathname === '/api/v1/photo/status') {
      const state = photoChecks.shift() ?? 'receiving';
      return typeof state === 'number' ? new Response(null, {status: state}) : Response.json({ phase: state });
    }
    const body = calls.at(-1)[2];
    // The five-second refresh can land between any two transfer requests.
    // Check its exact shape without counting it as a user action.
    if (backgroundReads && body.action === 'remote.state') {
      assert.deepEqual(calls.pop(), ['/api/v1/action', 'Bearer test-token', {action: 'remote.state', data: {}}]);
    }
    if (body.action === 'remote.state') return Response.json({ ...player, deviceId: 'AF12-BC34-5678', volume: { percent: 63, muted: false } });
    if (body.action === 'volume.control') return Response.json({ percent: 68, muted: body.data.command === 'mute' });
    if (body.action === 'input.text') return Response.json({ok:true});
    if (body.action === 'input.key' && body.data.key === 'Home') return Response.json({active:'', background:'spotify'});
    if (body.action === 'remote.media') {
      if (body.data.mediaView !== player.mediaView)
        return Response.json({error:'Controls changed.'}, {status:409});
      if (['forward', 'rewind'].includes(body.data.command))
        return Response.json({ ...player, seekHint: 'YouTube: Pause · ↑ timeline · ← / → · OK' });
      if (partial) {
        partial = false;
        return Response.json({ok:true});
      }
      return Response.json(player);
    }
    return Response.json({});
  }
  const file = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
  const type = types[file.split('.').pop()];
  if (!type || file.includes('/')) return new Response(null, { status: 404 });
  return new Response(fs.readFileSync(path.join(__dirname, file)), {
    headers: { 'Content-Type': type, 'Content-Security-Policy': csp }
  });
}
async function launchFeedback(js, click, waitFor) {
  const missing = 'App not installed. Check Settings → Applications.';
  const body = '{"error": "App not installed. Check Settings \\u2192 Applications."}';
  await waitFor('!checking && !busy');
  await js(`{
    const fetchBefore = window.fetch, reportBefore = message, originalToken = token;
    window.restoreLaunch = () => { window.fetch = fetchBefore; message = reportBefore; token = originalToken; };
    window.posts = [];
    window.notices = [];
    message = (...args) => { notices.push(args[0]); reportBefore(...args); };
    window.fetch = (url, options) => {
      if (url !== '/api/v1/action') return fetchBefore(url, options);
      const request = JSON.parse(options.body);
      posts.push(request);
      if (request.action !== 'app.launch') return fetchBefore(url, options);
      return new Promise(resolve => { window.finishLaunch = (body, status) => {
        delete window.finishLaunch;
        resolve(new Response(body, {status}));
      }; });
    };
    true;
  }`);
  const reject = 'Request rejected.';
  const lost = 'No response. Check your connection to Visus.';
  for (const [status, text, expected, superseded] of [
    [400, body, missing],
    [400, '{"error": "Unsupported or invalid request"}', 'Unsupported or invalid request'],
    [400, body + '\n', reject], [400, body.slice(0, -1) + ', "extra":true}', reject],
    [400, '{"error":"private-marker"}', reject], [400, '{', lost],
    [403, body, reject], [503, body, reject], [200, body, reject],
    ...['launch', 'home', 'disconnect', 'replace'].map(kind => [400, body, null, kind]),
  ]) {
    await click('[data-panel=apps]');
    await js('posts.length = notices.length = 0');
    await click('[data-app=youtube]');
    await waitFor('!!window.finishLaunch');
    if (superseded === 'launch') await click('[data-app=youtube]');
    if (superseded === 'home') await click('[data-key=Home]');
    if (superseded === 'disconnect') await js('interruptInput()');
    if (superseded === 'replace') await js("token = 'replacement-test-token'");
    await js(`finishLaunch(${JSON.stringify(text)}, ${status})`);
    await waitFor('!busy && !checking');
    const shown = await js('notices.filter(Boolean)');
    assert(!shown.includes('private-marker'));
    if (expected) {
      assert.equal(shown[0], expected);
      assert.equal(await js("$('#status').textContent"), expected);
    } else assert(!shown.includes(missing), 'Superseded launch flashed missing guidance');
    assert.equal(await js("$('#apps').hidden"), superseded === 'home', 'Only Home leaves Apps on failure');
    assert(await js('document.documentElement.scrollWidth <= innerWidth'));
    // Failure already drops queued input and refreshes playback state once.
    const sent = [{action: 'app.launch', data: {id: 'youtube'}}];
    if (superseded !== 'replace') sent.push({action:'remote.state', data:{}});
    assert.deepEqual(await js('posts.slice()'), sent);
  }
  await js('restoreLaunch(); panel("remote")');
  console.log('Missing app, generic errors, existing refresh and stale launch fences passed');
}

async function launchRepeats(wc, js, click, waitFor, expect, enter) {
  const button = '[data-app=youtube]';
  const launch = () => expect('app.launch', {id:'youtube'});
  const apps = async () => {
    await click('[data-panel=apps]');
    await js("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))");
  };
  wc.debugger.attach();
  await js(`{
    window.appRepeats = 0;
    $('[data-app=youtube]').addEventListener('keydown', e => {
      if (e.key === 'Enter' && e.repeat && e.isTrusted) appRepeats++;
    });
  }`);
  for (const missing of [false, true]) {
    await apps();
    await js("$('[data-app=youtube]').focus()");
    await waitFor("document.hasFocus() && document.activeElement.dataset.app === 'youtube'");
    // Hold only the first intercepted launch reply. Any accidental repeat
    // would reach the fixture as another real request, not another gate.
    await js(`{
      appRepeats = 0;
      const request = window.fetch;
      window.fetch = async (...args) => {
        if (JSON.parse(args[1].body).action !== 'app.launch') return request(...args);
        window.fetch = request;
        const response = await request(...args);
        await new Promise(resolve => { window.releaseApp = resolve; });
        return ${missing} ? new Response(missingReply, {status:400}) : response;
      };
      true;
    }`);
    await enter('keyDown');
    await waitFor('!!window.releaseApp');
    await enter('keyDown', true);
    await enter('keyDown', true);
    await waitFor('appRepeats === 2');
    assert(await js('busy && !pending.length'), 'Held Enter queued a launch');
    await js('releaseApp(); delete window.releaseApp');
    await launch();
    await waitFor('!checking && !busy');
    assert.deepEqual(calls, []);
    assert.equal(await js("$('#apps').hidden"), !missing);
    if (missing) {
      assert(await js("document.activeElement.dataset.app === 'youtube' && $('#status').textContent === missingApp"));
      await enter('keyDown', true);
      await waitFor('appRepeats === 3 && !busy');
      assert.deepEqual(calls, [], 'Held Enter retried a missing app');
    }
    await enter('keyUp');
    if (missing) {
      await enter('keyDown');
      await enter('keyUp');
      await launch();
      assert.deepEqual(calls, []);
    }
  }
  wc.debugger.detach();
  await apps();
  const box = await js("$('" + button + "').getBoundingClientRect().toJSON()");
  for (const type of ['mouseDown', 'mouseUp'])
    wc.sendInputEvent({type, x:Math.round(box.x + box.width / 2), y:Math.round(box.y + box.height / 2),
                       button:'left', clickCount:1});
  await launch();
  assert.deepEqual(calls, []);
  console.log('Delayed and missing launches ignored held Enter; fresh key and pointer passed');
}

async function youtubeRoutes(wc, js, click, waitFor, expect, enter) {
  const activate = async selector => {
    if (selector) await js("$('" + selector + "').focus()");
    await enter('keyDown');
    await enter('keyUp');
  };
  wc.debugger.attach();
  try {
    await click('[data-panel=apps]');
    await js("scrollTo(0, 0); $('[data-app=jellyfin]').focus()");
    for (const type of ['rawKeyDown', 'keyUp'])
      await wc.debugger.sendCommand('Input.dispatchKeyEvent', {type, key:'Tab', code:'Tab', windowsVirtualKeyCode:9});
    await waitFor("document.activeElement === $('[data-app=youtube]') && document.activeElement.matches(':focus-visible')");
    const help = await js(`(() => {
      const note = $('#youtube-help'), box = note.getBoundingClientRect();
      const buttons = [...document.querySelectorAll('#apps button')];
      const fits = buttons.every(button => {
        const rect = button.getBoundingClientRect();
        return rect.width >= 44 && rect.height >= 44 && rect.top > box.bottom && rect.bottom <= innerHeight &&
          button.scrollWidth <= button.clientWidth &&
          document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === button;
      });
      return {text:note.innerText, visible:fits && box.top >= 0 && box.height > 0 &&
        note.scrollWidth <= note.clientWidth && document.documentElement.scrollWidth <= innerWidth};
    })()`);
    assert(help.visible, 'YouTube guidance and app buttons must fit the small phone');
    assert.match(help.text, /official app.*TV’s setting.*Remote.*arrows and OK.*Apps → YouTube on the TV/);
    const {nodes} = await wc.debugger.sendCommand('Accessibility.getFullAXTree');
    const shortcut = nodes.find(n => n.role?.value === 'button' && n.name?.value === 'YouTube');
    assert.equal(shortcut?.description?.value, help.text, 'Missing YouTube shortcut description');
    assert.deepEqual(calls, [], 'Opening Apps or focusing YouTube sent a command');
    await activate();
    await expect('app.launch', {id:'youtube'});
    assert(await js("$('#apps').hidden && !$('#remote').hidden"), 'Launch should return to Remote');
    assert.deepEqual(calls, [], 'Direct shortcut dispatched another command');

    // The TV decides where these keys land. No fixed sequence selects a provider.
    await click('[data-panel=apps]');
    await activate('[data-panel=remote]');
    assert(await js("!$('#remote').hidden && !$('#youtube-help').getClientRects().length"));
    assert.deepEqual(calls, [], 'Switching panels must not launch an app');
    for (const key of ['Right', 'Return']) {
      await activate('#remote [data-key=' + key + ']');
      await expect('input.key', {key});
      assert.deepEqual(calls, [], 'Navigation must send only the selected key');
    }
  } finally {
    wc.debugger.detach();
  }
  console.log('YouTube shortcut and TV navigation stayed distinct with keyboard guidance at 320px');
}

async function enterActivations(wc, js, click, waitFor, expect, enter) {
  wc.debugger.attach();
  for (const [id, key] of [['remote', 'Back'], ['remote', 'Return'], ['touch', 'Return']]) {
    await click('[data-panel=' + id + ']');
    const selector = key === 'Back' ? 'button[data-key=Back]' : '#' + id + ' [data-key=Return]';
    await js("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))");
    const box = await js("$('" + selector + "').getBoundingClientRect().toJSON()");
    const x = Math.round(box.x + box.width / 2), y = Math.round(box.y + box.height / 2);
    for (const type of ['mouseDown', 'mouseUp'])
      wc.sendInputEvent({type, x, y, button:'left', clickCount:1});
    await expect('input.key', {key});
    await waitFor("document.hasFocus() && document.activeElement === $('" + selector + "')");
    assert.deepEqual(calls, []);

    // A repeat can arrive both while the original is pending and after it
    // settles. Neither may generate a native click or enqueue a second key.
    await js(`{
      window.returnRepeats = window.returnClicks = 0;
      document.activeElement.addEventListener('keydown', e => {
        if (e.key === 'Enter' && e.repeat && e.isTrusted) returnRepeats++;
      });
      document.activeElement.addEventListener('click', () => returnClicks++);
      const request = window.fetch;
      window.fetch = async (...args) => {
        if (JSON.parse(args[1].body).action !== 'input.key') return request(...args);
        window.fetch = request;
        const response = await request(...args);
        await new Promise(resolve => { window.finishReturn = resolve; });
        return response;
      };
      true;
    }`);
    await enter('keyDown');
    await waitFor('!!window.finishReturn');
    await enter('keyDown', true);
    await waitFor('returnRepeats === 1');
    assert(await js('busy && !pending.length && returnClicks === 1'), 'Queued repeat on ' + selector);
    await js('finishReturn(); delete window.finishReturn');
    await expect('input.key', {key});
    await enter('keyDown', true);
    await enter('keyUp');
    await waitFor('returnRepeats === 2 && !busy');
    assert.equal(await js('returnClicks'), 1, 'Repeated click on ' + selector);
    assert.deepEqual(calls, []);

    await enter('keyDown');
    await enter('keyUp');
    await expect('input.key', {key});
    await click(selector); // Detail-zero activation without keydown.
    await expect('input.key', {key});
    assert.deepEqual(calls, []);
  }
  wc.debugger.detach();
  console.log('Back, OK and Touch Enter ignored repeats before and after the reply');
}

async function checkTextHelp(wc, js, stage) {
  const help = await js(`(() => {
    const note = $('#text-help'), field = $('#text'), form = $('#keyboard');
    const box = note.getBoundingClientRect();
    const controls = [field, ...document.querySelectorAll('#touch button')];
    const fits = controls.every(control => {
      const rect = control.getBoundingClientRect();
      return rect.width >= 44 && rect.height >= 44 && rect.top >= 0 && rect.bottom <= innerHeight &&
        document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === control;
    });
    return {
      visible:fits && box.height > 0 && box.top >= $('#pad').getBoundingClientRect().bottom &&
        box.bottom <= form.getBoundingClientRect().top && note.scrollWidth <= note.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
      guidance:note.innerText, warning:$('#text-limit').textContent
    };
  })()`);
  assert(help.visible, stage + ': guidance and touch controls must fit');
  assert.match(help.guidance, /TV cursor.*focused.*Never send secrets/, stage);
  const {nodes} = await wc.debugger.sendCommand('Accessibility.getFullAXTree');
  const field = nodes.find(n => n.role?.value === 'textbox' && n.name?.value === 'Text for TV');
  assert(field?.description?.value.includes(help.guidance), stage + ': missing field guidance');
  if (help.warning) assert(field.description.value.includes(help.warning), stage + ': missing field warning');
}

async function textSubmissions(wc, js, click, waitFor, expect, enter) {
  const edit = text => js(`{
    $('#text').value = ${JSON.stringify(text)};
    $('#text').dispatchEvent(new Event('input', {bubbles:true}));
  }`);
  const button = '#keyboard button';
  const ready = "$('#keyboard button').textContent === 'Send' && !$('#keyboard button').disabled";
  const waiting = "$('#keyboard button').textContent === 'Sending' && $('#keyboard button').disabled";
  // Wait for the Touch panel to paint and focus the real form with a mouse.
  await js("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))");
  const box = await js("$('#text').getBoundingClientRect().toJSON()");
  for (const type of ['mouseDown','mouseUp'])
    wc.sendInputEvent({type, x:Math.round(box.x + 20), y:Math.round(box.y + 15), button:'left', clickCount:1});
  await waitFor("document.activeElement === $('#text') && document.hasFocus()");
  await js(`{
    window.textRepeats = 0;
    $('#text').addEventListener('keydown', e => {
      if (e.key === 'Enter' && e.repeat && e.isTrusted) textRepeats++;
    });
  }`);
  wc.debugger.attach();
  await checkTextHelp(wc, js, 'empty');
  for (const reason of ['repeat', 'success', 'edit', 'lost', 'malformed', 'queued', 'stale', 'blur', 'prior-error']) {
    const queued = ['queued', 'stale', 'blur', 'prior-error'].includes(reason);
    await edit('Orbit');
    if (reason === 'edit') await checkTextHelp(wc, js, 'filled');
    // Delay the intercepted response, not the request. Never send text to a TV.
    await js(`{
      const request = window.fetch;
      window.fetch = async (...args) => {
        window.fetch = request;
        const reply = await request(...args);
        await new Promise(resolve => { window.releaseText = resolve; });
        if ('${reason}' === 'lost') throw new TypeError('Fixture reply lost');
        if ('${reason}' === 'malformed') return Response.json(null);
        if ('${reason}' === 'prior-error') return Response.json({}, {status:503});
        return reply;
      };
      true;
    }`);
    if (queued) await js("action('input.key', {key:'Right'})");
    else if (reason === 'repeat') await enter('keyDown');
    else await click(button);
    await waitFor('!!window.releaseText');
    if (queued) await click(button);
    assert(await js(waiting));
    assert(await js("document.documentElement.scrollWidth <= innerWidth && " +
      "$('#keyboard button').scrollWidth <= $('#keyboard button').clientWidth"));
    await click(button);
    await js("$('#keyboard').requestSubmit()");
    if (reason === 'repeat') {
      await enter('keyDown', true);
      await waitFor('textRepeats === 1');
      await edit('Comet');
      await edit('Orbit'); // The same characters now belong to a newer edit.
    }
    if (reason === 'edit') {
      await edit('Comet');
      await checkTextHelp(wc, js, 'changed while sending');
    }
    assert.equal(await js("pending.filter(p => p.action === 'input.text').length"), Number(queued));
    if (reason === 'stale') await js('pending[0].start.time -= 3000');
    if (reason === 'blur') {
      await js("window.dispatchEvent(new Event('blur'))");
      assert(await js(ready));
    }
    await js('releaseText(); delete window.releaseText');
    if (queued) await expect('input.key', {key:'Right'});
    if (!queued || reason === 'queued') await expect('input.text', {text:'Orbit'});
    assert(await js(ready), reason);
    if (reason === 'malformed') assert(await js("$('#status').textContent.includes('Text result unknown')"));
    if (reason === 'repeat') {
      await enter('keyDown', true);
      await enter('keyUp');
      await waitFor('textRepeats === 2 && !busy');
    }
    const draft = ['success', 'queued'].includes(reason) ? '' : reason === 'edit' ? 'Comet' : 'Orbit';
    assert.equal(await js("$('#text').value"), draft, reason);
    if (reason === 'edit') await checkTextHelp(wc, js, 'changed after acknowledgement');
    assert.deepEqual(calls, [], reason + ' submitted again');
    if (draft) {
      await click(button);
      await expect('input.text', {text:draft});
      assert(await js("!$('#text').value"));
      assert.deepEqual(calls, []);
    }
  }
  wc.debugger.detach();
  console.log('Text submission, intervening edits, dropped input and fresh sends passed');
}

async function actionResults(js, click, waitFor, expect) {
  const malformed = [null, [], false, 1, 'unexpected'];
  const button = '#keyboard button';
  for (const [result, valid] of [[{ok:true}, true], [{}, true], ...malformed.map(value => [value, false])]) {
    await waitFor('!checking && !busy');
    // Keep the real intercepted Right request. Delay only its reply until
    // the text submission is queued, then check exactly what left the page.
    await js(`{
      $('#text').value = 'Orbit';
      const original = window.fetch;
      window.fetch = async (...args) => {
        window.fetch = original;
        await original(...args);
        await new Promise(resolve => { window.finishRight = resolve; });
        return Response.json(${JSON.stringify(result)});
      };
      action('input.key', {key:'Right'});
    }`);
    await waitFor('!!window.finishRight');
    await click(button);
    assert(await js("pending.length === 1 && pending[0].action === 'input.text' && " +
      "$('#keyboard button').disabled && $('#keyboard button').textContent === 'Sending'"));
    await js('finishRight(); delete window.finishRight');
    await expect('input.key', {key:'Right'});
    if (valid) await expect('input.text', {text:'Orbit'});
    assert.deepEqual(calls, []);
    assert(await js("!pending.length && !$('#keyboard button').disabled && $('#keyboard button').textContent === 'Send'"));
    assert.equal(await js("$('#text').value"), valid ? '' : 'Orbit');
    if (!valid) assert(await js("$('#status').textContent.includes('Result unknown')"));
    await click('[data-key=BackSpace]');
    await expect('input.key', {key:'BackSpace'});
    assert.deepEqual(calls, []);
    if (!valid) {
      await click(button);
      await expect('input.text', {text:'Orbit'});
      assert(await js("!$('#text').value"));
      assert.deepEqual(calls, []);
    }
  }

  // A periodic read can start between a Node-side idle check and the next
  // renderer task. Wait only before issuing, then arm and refresh together.
  for (const [index, result] of malformed.entries()) {
    const outcome = await js(`(async () => {
      for (let n = 0; checking || busy || !mediaView; n++) {
        if (n === 100) return 'timed out waiting for an idle player view';
        await new Promise(resolve => setTimeout(resolve, 20));
      }
      const original = window.fetch;
      let intercepted = 0;
      try {
        window.fetch = async (url, options) => {
          if (url !== '/api/v1/action' || options.method !== 'POST' ||
              options.body !== JSON.stringify({action:'remote.state', data:{}}))
            throw Error('Expected only a state read');
          if (++intercepted !== 1) throw Error('Duplicate state read');
          const response = await original(url, options);
          if (!response.ok) return response;
          return Response.json(${JSON.stringify(result)});
        };
        await refresh();
      } finally {
        window.fetch = original;
      }
      if (intercepted !== 1) return 'expected one intercepted state read';
      const controls = [...document.querySelectorAll('[data-media]')];
      const retired = () => !checking && !busy && !mediaView && controls.length === 6 &&
        controls.every(b => b.disabled) && $('#status').textContent.includes('TV status unavailable');
      if (!retired()) return 'playback not disabled before Stop';
      const before = revision;
      $('[data-media=stop]').click();
      if (!retired() || revision !== before || pending.length) return 'disabled Stop accepted input';
      await refresh();
      if (checking || busy || !mediaView || controls.some(b => b.disabled))
        return 'valid refresh did not restore playback controls';
      return 'ok';
    })()`);
    assert.equal(outcome, 'ok', 'Malformed state case ' + index + ': ' + outcome);
    assert.equal(calls.length, 0, 'Unexpected command in malformed state case ' + index);
  }
  console.log('Queued text and playback recovery after malformed action replies passed');
}

async function textLimit(wc, js, click, waitFor, expect, enter) {
  const button = '#keyboard button';
  const insert = text => wc.debugger.sendCommand('Input.insertText', {text});
  const select = (start, end) => js(`$('#text').setSelectionRange(${start}, ${end})`);
  const fit = 'x'.repeat(256);
  const warning = `(() => {
    const field = $('#text'), note = $('#text-limit');
    const rect = note.getBoundingClientRect();
    return field.getAttribute('aria-describedby').split(' ').includes(note.id) &&
      note.getAttribute('role') === 'alert' && note.textContent.includes('Nothing added') &&
      field.getAttribute('aria-invalid') === 'true' && $('#keyboard button').disabled &&
      rect.height > 0 && rect.top >= $('#keyboard').getBoundingClientRect().bottom &&
      rect.bottom <= innerHeight && note.scrollWidth <= note.clientWidth &&
      document.documentElement.scrollWidth <= innerWidth;
  })()`;
  const send = async text => {
    assert(await js("!$('#keyboard button').disabled && !$('#text-limit').textContent"));
    assert.deepEqual(calls, []);
    await click(button);
    await expect('input.text', {text});
    assert(await js("!$('#text').value"));
    assert.deepEqual(calls, []);
  };
  await js("$('#text').focus()");
  await waitFor("innerWidth === 320 && document.activeElement === $('#text') && document.hasFocus()");
  wc.debugger.attach();
  await insert(fit + 'y');
  assert.equal(await js("$('#text').value"), '');
  assert(await js(warning));
  await checkTextHelp(wc, js, 'overflow');
  await insert(fit);
  await send(fit);

  // The replacement, not just the incoming text, determines what fits.
  await insert(fit);
  await select(10, 12);
  await insert('abc');
  assert.equal(await js("$('#text').value"), fit);
  assert(await js(warning));
  await click(button);
  await js("$('#keyboard').requestSubmit()");
  const repeats = await js('textRepeats');
  await enter('keyDown');
  await enter('keyDown', true);
  await enter('keyUp');
  await waitFor('textRepeats > ' + repeats);
  assert(await js(warning));
  assert.deepEqual(calls, []);
  await select(10, 12);
  await insert('ab');
  await send(fit.slice(0, 10) + 'ab' + fit.slice(12));

  await insert(fit.slice(1));
  await insert('🪐');
  assert(await js(warning));
  assert.equal(await js("$('#text').value"), fit.slice(1));
  await select(254, 255);
  await insert('🪐');
  await send(fit.slice(2) + '🪐');

  // Native rejection at capacity used to emit no input, so the first
  // command's acknowledgement cleared the draft under the attempted edit.
  await insert(fit);
  await js(`{
    const original = window.fetch;
    window.fetch = async (...args) => {
      window.fetch = original;
      const response = await original(...args);
      await new Promise(resolve => { window.finishText = resolve; });
      return response;
    };
    true;
  }`);
  await click(button);
  await waitFor('!!window.finishText');
  await insert('z');
  assert(await js(warning));
  await js('finishText(); delete window.finishText');
  await expect('input.text', {text:fit});
  assert.equal(await js("$('#text').value"), fit);
  assert(await js(warning));
  await js("$('#keyboard').requestSubmit()");
  await select(255, 256);
  await insert('z');
  await send(fit.slice(1) + 'z');
  wc.debugger.detach();
}

// Synthetic beforeinput only. This tests what the remote does with the
// supplied string, not what a particular browser exposes during a paste.
async function pasteLimit(js, click, waitFor, expect) {
  const full = 'x'.repeat(256);
  const probe = (start, end, data, options = {}) => js(`(() => {
    const field = $('#text');
    field.focus();
    field.setSelectionRange(${start}, ${end}, 'backward');
    const before = field.value, revision = draftRevision, direction = field.selectionDirection;
    const event = new InputEvent('beforeinput', {
      bubbles:true, cancelable:true, inputType:'insertFromPaste',
      data:${JSON.stringify(data)}, ...${JSON.stringify(options)}
    });
    field.dispatchEvent(event);
    return {
      canceled:event.defaultPrevented, warning:textBlocked, disabled:sendText.disabled,
      revisions:draftRevision - revision,
      preserved:field.value === before && field.selectionStart === ${start} &&
        field.selectionEnd === ${end} && field.selectionDirection === direction
    };
  })()`);
  const allowed = {canceled:false, warning:false, disabled:false, revisions:0, preserved:true};
  const blocked = {canceled:true, warning:true, disabled:true, revisions:1, preserved:true};
  await js(`$('#text').value = '${full}'; $('#text').dispatchEvent(new Event('input',{bubbles:true}))`);
  for (const [data, options] of [[null, {}], ['', {}], ['ab', {}], ['🪐', {}],
    ['abc', {cancelable:false}], ['abc', {isComposing:true}], ['abc', {inputType:'insertReplacementText'}],
    ['a\nb', {}], ['a\rb', {}], ['a\u2028b', {}]]) {
    assert.deepEqual(await probe(10, 12, data, options), allowed, 'Unobservable or fitting paste changed the draft');
  }
  assert.deepEqual(await probe(0, 256, full), allowed, 'Exact full replacement');
  assert.deepEqual(await probe(254, 256, '🪐'), allowed, 'Two units fit at the end');
  assert.deepEqual(await probe(10, 12, 'abc'), blocked, 'Oversized middle replacement');
  assert.deepEqual(await probe(0, 256, full + 'y'), blocked, 'Oversized full replacement');
  assert.deepEqual(await probe(255, 256, '🪐'), blocked, 'Two units replacing one');
  assert.deepEqual(await probe(256, 256, 'z'), blocked, 'Append at capacity');
  await click('#keyboard button');
  await js("$('#keyboard').requestSubmit()");
  assert.deepEqual(calls, [], 'Blocked paste submitted');
  // An admitted event alone is not a correction. Model a subsequent edit
  // explicitly; dispatching beforeinput does not change a field's value.
  const correction = async replacement => {
    assert.deepEqual(await probe(10, 12, replacement), {...allowed, warning:true, disabled:true},
      'Warning cleared before the correcting input');
    await js(`{
      $('#text').setRangeText('${replacement}', 10, 12, 'end');
      $('#text').dispatchEvent(new Event('input', {bubbles:true}));
    }`);
    assert(await js("!sendText.disabled && !$('#text-limit').textContent"), 'Correction did not restore Send');
  };
  await correction('ab');
  const edited = full.slice(0, 10) + 'ab' + full.slice(12);
  await js(`{
    const original = window.fetch;
    window.fetch = async (...args) => {
      if (JSON.parse(args[1].body).action !== 'input.text') return original(...args);
      window.fetch = original;
      const response = await original(...args);
      await new Promise(resolve => { window.finishPaste = resolve; });
      return response;
    };
    true;
  }`);
  await click('#keyboard button');
  await waitFor('!!window.finishPaste');
  assert.deepEqual(await probe(10, 12, 'abc'), blocked, 'Overflow during pending Send');
  await js('finishPaste(); delete window.finishPaste');
  await expect('input.text', {text:edited});
  assert.equal(await js("$('#text').value"), edited, 'Late reply erased the draft');
  assert(await js("!textWaiting && sendText.disabled && $('#text-limit').textContent.includes('Nothing added')"),
    'Late reply cleared the warning');
  await js("$('#keyboard').requestSubmit()");
  assert.deepEqual(calls, [], 'Late reply allowed another Send');
  await correction('cd');
  await click('#keyboard button');
  await expect('input.text', {text:full.slice(0, 10) + 'cd' + full.slice(12)});
  assert(await js("!$('#text').value"), 'Fresh Send not acknowledged');
  assert.deepEqual(calls, [], 'Unexpected input after correction');
  console.log('Synthetic paste boundaries, selection, correction and delayed reply passed');
}

async function textAcknowledgements(js, click, waitFor, expect) {
  // The earlier blur case invalidated the playback view.
  await js('refresh()');
  await waitFor('!!mediaView && !busy && !checking');
  const unrelated = {active:'youtube', background:'', mediaView:'c'.repeat(32)};
  for (const result of [{}, {ok:false}, {ok:1}, {ok:'true'}, unrelated, {...unrelated, ok:true}]) {
    await waitFor('!busy && !checking');
    // Change only the intercepted reply. A text response cannot replace the
    // current player, even if a future acknowledgement carries extra fields.
    await js(`{
      const request = window.fetch;
      window.fetch = async (...args) => {
        window.fetch = request;
        await request(...args);
        return Response.json(${JSON.stringify(result)});
      };
      window.textPlayer = [mediaView, $('#active').textContent];
      $('#text').value = 'Orbit';
      $('#keyboard').requestSubmit();
    }`);
    await expect('input.text', {text:'Orbit'});
    assert.deepEqual(calls, [], 'Unexpected repeat after text reply');
    assert(await js("mediaView === textPlayer[0] && $('#active').textContent === textPlayer[1]"));
    assert(await js("!$('#keyboard button').disabled"));
    if (result.ok !== true) {
      assert(await js("$('#text').value === 'Orbit' && $('#status').textContent.includes('Text result unknown')"));
      await click('#keyboard button');
      await expect('input.text', {text:'Orbit'});
      assert.deepEqual(calls, []);
    }
    assert(await js("!$('#text').value"));
  }
  await js('delete window.textPlayer');
}

// Forget removes local access. It cannot recall the Right already received
// by the fixture, and says nothing about revocation on the TV.
async function forgetPairing(win, js, click, waitFor, expect) {
  const paired = `token && localStorage.getItem(storageKey) === token &&
    $('#pair').hidden && !$('main').hidden && !$('#power').hidden && !$('#device-id').hidden`;
  const forgotten = `!token && localStorage.getItem(storageKey) === null &&
    !$('#pair').hidden && $('main').hidden && $('#power').hidden &&
    $('#device-id').hidden && !$('#device-id').textContent && !$('#text').value &&
    !pending.length && !textWaiting && $('#status').textContent === 'Not paired'`;
  await win.loadURL(origin + '/?forget=1#pair=forget-fixture');
  await waitFor('!pairing && !checking && !!mediaView');
  assert.deepEqual(calls.shift(), ['/api/v1/pair', null, {code:'forget-fixture'}]);
  await expect('remote.state');
  for (const accept of [false, true]) {
    assert(await js(paired), 'Forget needs visible paired controls');
    assert.deepEqual(calls, [], 'Unexpected input before Forget');
    // Hold only the intercepted Right reply, never a periodic state read.
    await js(`{
      Object.defineProperty(navigator, 'onLine', {value:true, configurable:true});
      const original = window.fetch;
      window.fetch = async (url, options) => {
        const body = url === '/api/v1/action' && JSON.parse(options.body);
        if (body.action !== 'input.key' || body.data.key !== 'Right') return original(url, options);
        window.fetch = original;
        const reply = await original(url, options);
        await new Promise(resolve => { window.releaseRight = resolve; });
        return reply;
      };
      $('#remote [data-key=Right]').click();
    }`);
    await waitFor('!!window.releaseRight && busy');
    await click('[data-panel=touch]');
    await js(`{
      const edit = text => {
        $('#text').value = text;
        $('#text').dispatchEvent(new Event('input', {bubbles:true}));
      };
      edit('Orbit');
      $('#keyboard button').click();
      $('[data-key=BackSpace]').click();
      edit('Comet');
    }`);
    const queued = `busy && textWaiting && pending.length === 2 &&
      pending[0].action === 'input.text' && pending[0].data.text === 'Orbit' &&
      pending[1].action === 'input.key' && pending[1].data.key === 'BackSpace' &&
      $('#text').value === 'Comet'`;
    assert(await js(queued), 'Missing queued text, Backspace or newer draft');
    assert.equal(await js(`(() => {
      let prompts = 0;
      window.confirm = () => { prompts++; return ${accept}; };
      try { $('#forget').click(); } finally { delete window.confirm; }
      return prompts;
    })()`), 1, 'Expected one Forget confirmation');
    assert(await js(accept ? forgotten : paired), 'Wrong access before Right settled');
    assert(await js(accept ? 'busy' : queued), 'Forget disturbed the issued command or Cancel lost input');
    assert.equal(calls.length, 1, 'Only Right should have reached the fixture');
    await js('releaseRight(); delete window.releaseRight');
    await expect('input.key', {key:'Right'});
    if (!accept) {
      await expect('input.text', {text:'Orbit'});
      await expect('input.key', {key:'BackSpace'});
      assert(await js("$('#text').value === 'Comet'"), 'Late acknowledgement erased newer draft');
    }
    assert(await js(accept ? forgotten : paired), 'Late reply changed local access');
    assert(await js('!pending.length && !textWaiting'), 'Input still reserved after settlement');
    assert.deepEqual(calls, [], 'Unexpected dispatch after Right settled');

    const loaded = require('node:events').once(win.webContents, 'did-finish-load');
    win.reload();
    await loaded;
    await waitFor('!checking && !busy');
    if (!accept) await expect('remote.state');
    assert(await js(accept ? forgotten : paired), 'Reload changed local access');
    assert(await js("!$('#text').value && !pending.length && !textWaiting"), 'Reload restored draft or queue');
    assert.deepEqual(calls, [], 'Unexpected dispatch on reload');
  }
  console.log('Cancel preserved queued input; Forget cleared access and queue through late reply and reload');
}

async function run() {
  const s = session.fromPartition('visus-test');
  s.protocol.handle('https', serve);
  const win = new BrowserWindow({ show: true, width: 360, height: 740, useContentSize: true,
    webPreferences: { session: s, sandbox: true, backgroundThrottling: false } });
  const wc = win.webContents;
  const js = code => wc.executeJavaScript(code);
  const click = selector => js(`document.querySelector('${selector}').click()`);
  async function waitFor(expression, attempts = 100) {
    for (let i = 0; i < attempts; i++) {
      if (await js(expression)) return;
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    throw Error(`Timed out: ${expression}; status: ${await js('document.body.innerText')}`);
  }
  async function expect(action, data = {}) {
    // Native mouse events can reach Chromium after the next JS task.
    for (let i = 0; !calls.length && i < 100; i++) {
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    await waitFor('!busy');
    assert.deepEqual(calls.shift(), ['/api/v1/action', 'Bearer test-token', { action, data }]);
  }
  await win.loadURL(origin + '/#pair=fake_-code');
  await waitFor('!document.querySelector("main").hidden');
  assert.equal(await js('location.hash'), '');
  assert.deepEqual(calls.shift(), ['/api/v1/pair', null, { code: 'fake_-code' }]);
  await expect('remote.state');
  // A fresh link may open with an existing valid pairing in browser storage.
  for (const result of ['expired', 'invalid', 'accepted']) {
    await win.loadURL(origin + '/?reload=' + result + '#pair=delayed');
    await waitFor('pairing');
    assert(await js("$('main').hidden && $('#power').hidden && $('#pair').hidden"), 'Old controls visible');
    assert.equal(await js('location.hash'), '');
    await js("action('input.key', {key:'Return'}); true");
    for (let i = 0; i < 100 && !finishPair; i++) await new Promise(resolve => setTimeout(resolve, 10));
    assert.deepEqual(calls.splice(0), [['/api/v1/pair', null, { code: 'delayed' }]]);
    finishPair(result);
    finishPair = null;
    await waitFor('!pairing && !$("main").hidden');
    if (result === 'accepted') {
      await waitFor('!checking');
      assert.deepEqual(calls.shift(), ['/api/v1/action', 'Bearer replacement-test-token',
        {action: 'remote.state', data: {}}]);
      assert(await js("token === 'replacement-test-token' && localStorage.getItem(storageKey) === token"));
    } else {
      assert(await js("token === 'test-token' && localStorage.getItem(storageKey) === token"));
      assert(await js("$('#status').textContent.includes('Invalid')"));
    }
    assert.deepEqual(calls, []);
  }
  await win.loadURL(origin + '/?reset=1#pair=fake_-code');
  await waitFor('!pairing && !$("main").hidden');
  assert.deepEqual(calls.shift(), ['/api/v1/pair', null, { code: 'fake_-code' }]);
  await expect('remote.state');
  await win.loadURL(origin + '/');
  await expect('remote.state');
  backgroundReads = true;
  await js('refresh()');
  assert.deepEqual(calls, []);
  // Loopback-only Chromium reports offline even though HTTPS is intercepted.
  await js("Object.defineProperty(navigator, 'onLine', {value: true, configurable: true}); true");
  await waitFor('$("#active").textContent === "Joyn" && $("#level").value === 63');
  assert(await js('!$("#device-id").hidden && $("#device-id").textContent.endsWith("AF12-BC34-5678")'));
  if (process.env.VISUS_PREVIEW) {
    await js('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))');
    const screenshot = await wc.capturePage();
    fs.writeFileSync(process.env.VISUS_PREVIEW, screenshot.toPNG());
  }
  for (const key of ['Up', 'Down', 'Left', 'Right', 'Return', 'Home', 'Back', 'Menu']) {
    await click(`[data-key=${key}]`);
    await expect('input.key', { key });
  }
  await waitFor('!checking && !!mediaView');
  for (const [kind, commands] of Object.entries({media: ['playpause','previous','next','stop','forward','rewind'], volume: ['up','down','mute']})) {
    for (const command of commands) {
      await click(`[data-${kind}=${command}]`);
      if (kind === 'media') await expect('remote.media', {command, mediaView:player.mediaView});
      else await expect('volume.control', {command});
      if (['forward', 'rewind'].includes(command))
        assert.match(await js('$("#status").textContent'), /timeline/);
      if (command === 'mute') assert.equal(await js('$("[data-volume=mute]").textContent'), 'Unmute');
    }
  }
  // A refresh can finish between pointerdown and click with the same label.
  const spotify = view => ({active:'', background:'spotify', mediaView:view});
  const firstView = 'a'.repeat(32), secondView = 'b'.repeat(32);
  player = spotify(firstView);
  await js('refresh()');
  await waitFor('mediaView === "a".repeat(32)');
  const stop = await js("$('[data-media=stop]').getBoundingClientRect().toJSON()");
  const stopPress = {x:Math.round(stop.x + 20), y:Math.round(stop.y + 20), button:'left', clickCount:1};
  await js(`{
    const button = $('[data-media=stop]');
    window.stopClicks = 0;
    button.addEventListener('pointerdown', () => window.pressing = true);
    button.addEventListener('click', () => window.stopClicks++);
  }`);
  wc.sendInputEvent({type:'mouseDown', ...stopPress});
  await waitFor('window.pressing');
  assert.deepEqual(calls, [], 'Stop sent on press');
  player = spotify(secondView);
  await js('refresh()');
  await waitFor('mediaView === "b".repeat(32)');
  wc.sendInputEvent({type:'mouseUp', ...stopPress});
  await waitFor('stopClicks === 1 && !busy');
  assert.deepEqual(calls, [], 'Held Stop switched players');
  wc.sendInputEvent({type:'mouseDown', ...stopPress});
  wc.sendInputEvent({type:'mouseUp', ...stopPress});
  await expect('remote.media', {command:'stop', mediaView:secondView});
  await click('[data-media=stop]');
  await expect('remote.media', {command:'stop', mediaView:secondView});
  await js("$('[data-media=stop]').focus()");
  await js(`document.activeElement.addEventListener('keydown', () => window.spaceDown = true);
    document.activeElement.addEventListener('keyup', e => window.spaceCancelled = e.defaultPrevented)`);
  wc.sendInputEvent({type:'keyDown', keyCode:'Space'});
  await waitFor('window.spaceDown');
  assert.deepEqual(calls, [], 'Stop sent before Space release');
  player = spotify(firstView);
  await js('refresh()');
  assert(await js("document.activeElement.dataset.media === 'stop' && mediaView === 'a'.repeat(32)"));
  wc.sendInputEvent({type:'keyUp', keyCode:'Space'});
  await waitFor('window.spaceCancelled && !busy');
  assert.deepEqual(calls, [], 'Held Space switched players');
  for (const type of ['keyDown','keyUp']) wc.sendInputEvent({type, keyCode:'Space'});
  await expect('remote.media', {command:'stop', mediaView:firstView});

  // Chromium generates native detail-zero clicks for Enter repeats.
  wc.debugger.attach();
  const enter = (type, autoRepeat = false) => wc.debugger.sendCommand('Input.dispatchKeyEvent', {
    type, key:'Enter', code:'Enter', windowsVirtualKeyCode:13, autoRepeat,
    ...(type === 'keyDown' ? {text:'\r'} : {})
  });
  await js(`document.activeElement.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.repeat && e.isTrusted) window.heldEnter = true;
  })`);
  await enter('keyDown');
  await expect('remote.media', {command:'stop', mediaView:firstView});
  player = spotify(secondView);
  await js('refresh()');
  await enter('keyDown', true);
  await enter('keyUp');
  await waitFor('window.heldEnter && !busy');
  assert.deepEqual(calls, [], 'Held Enter switched players');
  await enter('keyDown');
  await enter('keyUp');
  await expect('remote.media', {command:'stop', mediaView:secondView});
  wc.debugger.detach();

  // Old Core, malformed revision and partial target replies must not
  // inherit the previous player, even if the public label is identical.
  for (const incomplete of [spotify(undefined), spotify('bad'), {mediaView:firstView}]) {
    player = incomplete;
    await js('refresh()');
    assert(await js("!mediaView && [...document.querySelectorAll('[data-media]')].every(b => b.disabled)"));
    await click('[data-media=playpause]');
    assert.deepEqual(calls, []);
  }
  player = spotify(firstView);
  await js('refresh()');
  // Stale at tap: refuse once, refresh state, never replay on the replacement.
  player = spotify(secondView);
  await click('[data-media=stop]');
  await expect('remote.media', {command:'stop', mediaView:firstView});
  await waitFor('!checking && mediaView === "b".repeat(32)');
  assert.deepEqual(calls, []);
  await click('[data-media=playpause]');
  await expect('remote.media', {command:'playpause', mediaView:secondView});

  // A tap queued behind a manual state read must not pick up its revision.
  await js(`{
    const original = window.fetch;
    window.fetch = async (...args) => {
      window.fetch = original;
      await new Promise(resolve => window.resumeCheck = resolve);
      return original(...args);
    };
    $('#check').click();
    $('[data-media=stop]').click();
  }`);
  assert(await js('pending.length === 1 && pending[0].data.mediaView === mediaView'));
  player = spotify(firstView);
  await js('resumeCheck(); delete window.resumeCheck');
  await waitFor('!busy && !checking && mediaView === "a".repeat(32)');
  assert.deepEqual(calls, [], 'Queued Stop was rebound');

  // A bare acknowledgement (e.g. consumed Stop) and a Home response
  // without a revision both require a fresh read before another tap.
  for (const command of ['stop', 'Home']) {
    await js(`{
      const original = window.fetch;
      window.fetch = async (...args) => {
        if (JSON.parse(args[1].body).action === 'remote.state') {
          window.fetch = original;
          await new Promise(resolve => window.resumeState = resolve);
        }
        return original(...args);
      };
      true;
    }`);
    if (command === 'stop') {
      partial = true;
      await click('[data-media=stop]');
      await expect('remote.media', {command, mediaView:firstView});
    } else {
      await click('[data-key=Home]');
      await expect('input.key', {key:'Home'});
    }
    await waitFor('!!window.resumeState && !mediaView');
    await click('[data-media=stop]');
    assert.deepEqual(calls, []);
    await js('resumeState(); delete window.resumeState');
    await waitFor('!checking && !!mediaView');
  }
  await launchFeedback(js, click, waitFor);
  await launchRepeats(wc, js, click, waitFor, expect, enter);
  for (const id of ['jellyfin','youtube','netflix','prime','disney','spotify','joyn','Videos','Music']) {
    await click('[data-panel=apps]');
    await click(`[data-app=${id}]`);
    await expect('app.launch', { id });
  }
  for (const [width, height] of [[320, 568], [390, 844], [360, 740]]) {
    win.setContentSize(width, height);
    await waitFor('innerWidth === ' + width + ' && innerHeight === ' + height);
    if (width === 320) await youtubeRoutes(wc, js, click, waitFor, expect, enter);
    assert(await js(`[...document.querySelectorAll('#remote button')].every(button => {
      const box = button.getBoundingClientRect();
      const hit = document.elementFromPoint(box.x + box.width/2, box.y + box.height/2);
      return box.width >= 44 && box.height >= 44 && hit?.closest('button') === button;
    })`), 'Every D-pad button must be independently tappable');
    assert(await js('document.documentElement.scrollWidth <= innerWidth'));
  }
  const arrow = await js("$('[data-key=Up]').getBoundingClientRect().toJSON()");
  const point = { x: Math.round(arrow.x + 25), y: Math.round(arrow.y + 25), button: 'left', clickCount: 1 };
  wc.sendInputEvent({ type: 'mouseDown', ...point });
  await expect('input.key', { key: 'Up' });
  await expect('input.key', { key: 'Up' });
  wc.sendInputEvent({ type: 'mouseUp', ...point });
  await waitFor('!hold');
  await new Promise(resolve => setTimeout(resolve, 220));
  assert.deepEqual(calls, []);
  // A second input (e.g. keyboard) opens a modal during a real hold.
  for (const selector of ['#power', '#send-photo', '#send-video', '#forget']) {
    const sharing = selector.startsWith('#send-');
    await click(sharing ? '[data-panel=apps]' : '[data-panel=remote]');
    const button = sharing ? '[data-volume=up]' : '[data-key=Up]';
    const box = await js("document.querySelector('" + button + "').getBoundingClientRect().toJSON()");
    assert(await js("!!document.querySelector('" + selector + "').offsetWidth"));
    const press = { ...point, x: Math.round(box.x + 22), y: Math.round(box.y + 22) };
    wc.sendInputEvent({ type: 'mouseDown', ...press });
    const check = () => sharing ? expect('volume.control', { command: 'up' }) : expect('input.key', { key: 'Up' });
    await check();
    if (selector === '#forget') await js("window.confirm = () => false; true");
    await click(selector);
    if (selector !== '#forget') assert(await js("!!document.querySelector('dialog[open]')"));
    assert(await js('!hold'), 'Repeat survived ' + selector);
    await new Promise(resolve => setTimeout(resolve, 500));
    wc.sendInputEvent({ type: 'mouseUp', ...press });
    await waitFor('!busy');
    assert.deepEqual(calls, [], 'Repeat behind ' + selector);
    if (selector === '#power') await click('#cancel');
    if (selector === '#forget') await js("delete window.confirm");
    if (sharing) await js('closePhoto.click()');
    await waitFor("!document.querySelector('dialog[open]')");
    await click(button);
    await check();
  }
  await enterActivations(wc, js, click, waitFor, expect, enter);
  await click('[data-panel=touch]');
  await js(`$('#text').value='München'; $('#keyboard').requestSubmit()`);
  await expect('input.text', { text: 'München' });
  assert(await js("!$('#text').value"));
  win.setContentSize(320, 568);
  await waitFor('innerWidth === 320 && innerHeight === 568');
  await textSubmissions(wc, js, click, waitFor, expect, enter);
  await textAcknowledgements(js, click, waitFor, expect);
  await actionResults(js, click, waitFor, expect);
  await textLimit(wc, js, click, waitFor, expect, enter);
  await pasteLimit(js, click, waitFor, expect);
  win.setContentSize(360, 740);
  await waitFor('innerWidth === 360');
  await click('[data-key=BackSpace]');
  await expect('input.key', { key: 'BackSpace' });
  const { x, y } = await js(`$('#pad').getBoundingClientRect().toJSON()`);
  const mouse = (type, dx = 0) => wc.sendInputEvent({ type, x: Math.round(x + 25 + dx), y: Math.round(y + 25), button: 'left', clickCount: 1 });
  mouse('mouseDown'); mouse('mouseMove', 10); mouse('mouseUp', 10);
  await waitFor('!drag && !busy');
  await expect('input.pointer', { dx: 30, dy: 0 });
  mouse('mouseDown'); mouse('mouseUp');
  await expect('input.pointer', { click: true });
  assert.deepEqual(calls, []);
  await waitFor('document.hasFocus() && document.activeElement === pad');

  // The pad has its own detail-zero click path, separate from Return.
  await js(`{
    window.padRepeats = 0;
    pad.addEventListener('keydown', e => {
      if (e.key === 'Enter' && e.repeat && e.isTrusted) padRepeats++;
    });
    const request = window.fetch;
    window.fetch = async (...args) => {
      if (JSON.parse(args[1].body).action !== 'input.pointer') return request(...args);
      window.fetch = request;
      const response = await request(...args);
      await new Promise(resolve => { window.finishTap = resolve; });
      return response;
    };
    true;
  }`);
  wc.debugger.attach();
  await enter('keyDown');
  await waitFor('!!window.finishTap');
  await enter('keyDown', true);
  await waitFor('padRepeats === 1');
  assert(await js('busy && !pending.length'), 'Held Enter queued a touchpad click');
  await js('finishTap(); delete window.finishTap');
  await expect('input.pointer', {click:true});
  await enter('keyDown', true);
  await enter('keyUp');
  await waitFor('padRepeats === 2 && !busy');
  assert.deepEqual(calls, [], 'Held Enter repeated a touchpad click');
  await enter('keyDown');
  await enter('keyUp');
  await expect('input.pointer', {click:true});
  wc.debugger.detach();
  await click('#pad');
  await expect('input.pointer', {click:true});
  assert.deepEqual(calls, []);

  await js("window.padUps = 0; pad.addEventListener('pointerup', () => padUps++)");
  for (const interruption of ['offline', 'blur']) {
    const before = await js('padUps');
    mouse('mouseDown');
    await waitFor('Boolean(drag)');
    await js(`window.dispatchEvent(new Event('${interruption}'))`);
    mouse('mouseUp');
    await waitFor('padUps > ' + before + ' && !drag && !busy');
    assert.deepEqual(calls, [], interruption + ' left a stale touchpad click');
  }
  await js("Object.defineProperty(navigator, 'onLine', {value: false}); true");
  await js("pad.addEventListener('pointerdown', () => window.offlineDown = true, {once:true})");
  mouse('mouseDown');
  await waitFor('window.offlineDown');
  await js("Object.defineProperty(navigator, 'onLine', {value: true}); true");
  mouse('mouseUp');
  await waitFor('padUps === 3 && !drag && !busy');
  assert.deepEqual(calls, [], 'An offline gesture survived reconnect');
  mouse('mouseDown'); mouse('mouseUp');
  await expect('input.pointer', { click: true });
  const beforeDialog = await js('padUps');
  mouse('mouseDown');
  await waitFor('Boolean(drag)');
  await click('#power');
  await click('#cancel');
  mouse('mouseUp');
  await waitFor('padUps > ' + beforeDialog + ' && !drag && !busy');
  assert.deepEqual(calls, [], 'Old touch released after power dialog');
  mouse('mouseDown'); mouse('mouseUp');
  await expect('input.pointer', { click: true });
  // Hold a real fixture reply so the next key is queued, not sent.
  for (const reason of ['blur', 'offline', 'clock', 'normal', 'rollback']) {
    await js(`{
      const request = window.fetch;
      window.fetch = async (...args) => {
        window.fetch = request;
        const reply = await request(...args);
        await new Promise(resolve => { window.releaseReply = resolve; });
        return reply;
      };
      action('input.key', {key:'Right'});
    }`);
    await waitFor('!!window.releaseReply');
    assert(await js(`{
      $('#remote [data-key=Return]').click();
      pending.length === 1 && pending[0].data.key === 'Return';
    }`));
    if (reason === 'rollback') {
      // Hold Right beyond the cutoff, but let the queued OK look only 250 ms old.
      const elapsed = await js(`(async () => {
        const start = performance.now();
        await new Promise(resolve => setTimeout(resolve, 2150));
        window.wallBefore = Date.now;
        const young = pending[0].start.time + 250;
        Date.now = () => young;
        return performance.now() - start;
      })()`);
      assert(elapsed > 2000);
    }
    await js(`{
      if ('${reason}' === 'clock') pending[0].start.time += 60000;
      if (['blur', 'offline'].includes('${reason}')) window.dispatchEvent(new Event('${reason}'));
      releaseReply();
      delete window.releaseReply;
    }`);
    await expect('input.key', { key: 'Right' });
    if (reason === 'rollback') {
      await js('Date.now = wallBefore; delete window.wallBefore');
    }
    if (reason === 'normal') await expect('input.key', { key: 'Return' });
    assert.deepEqual(calls, [], reason + ' released an unexpected queued key');
  }
  await click('#power'); await click('#cancel');
  assert.deepEqual(calls, []);
  for (const command of ['reboot','poweroff']) {
    await click('#power'); await click(`[data-power=${command}]`);
    await expect('power', { command });
  }
  for (const id of ['touch','apps','remote']) {
    await click(`[data-panel=${id}]`);
    assert(await js('document.documentElement.scrollWidth <= innerWidth'));
  }
  await js("renderState({active:'', background:'spotify'})");
  assert.equal(await js("$('#active').textContent"), 'Spotify · background');
  await click('[data-panel=apps]');
  win.setContentSize(320, 568);
  await waitFor('innerWidth === 320');
  assert(await js('!$("#desktop-file")?.offsetWidth'));
  await click('#send-photo');
  assert.deepEqual(await js(`(async () => {
    const canvas = document.createElement('canvas');
    canvas.width = 1200; canvas.height = 2400;
    const {width, height, pixels} = await displayPixels(await new Promise(r => canvas.toBlob(r)));
    return [width, height, pixels.length];
  })()`), [540, 1080, 540 * 1080 * 3]);
  // Intercept the hidden input's click; never open a desktop file picker.
  await js(`{
    window.chooser = null;
    document.addEventListener('click', event => {
      if (!['photo-file', 'desktop-picker'].includes(event.target.id)) return;
      event.preventDefault();
      window.chooser = event.target;
    }, true);
    true;
  }`);
  await click('#photo-select');
  assert(await js("chooser?.accept === 'image/jpeg,image/png'"));
  await js("window.oldInput = chooser; true");
  await click('#photo-close');
  await waitFor('!sharing.open');
  await click('#send-photo');
  await click('#photo-select');
  await js(`{
    const files = new DataTransfer();
    files.items.add(new File([new Uint8Array(8)], 'sample.png', {type:'image/png'}));
    oldInput.files = files.files;
    oldInput.dispatchEvent(new Event('change'));
    delete window.oldInput;
    true;
  }`);
  assert(await js("photoStatus.textContent.includes('Only display pixels') && !transfer && !selectPhoto.disabled"),
         'Old chooser reached replacement dialog');
  await js(`{
    chooser.dispatchEvent(new Event('cancel', {bubbles:true}));
    const files = new DataTransfer();
    files.items.add(new File([new Uint8Array(8)], 'sample.png', {type:'image/png'}));
    chooser.files = files.files;
    chooser.dispatchEvent(new Event('change'));
    true;
  }`);
  assert(await js("sharing.open && !transfer && !selectPhoto.disabled && photoStatus.textContent.includes('Only display pixels')"),
         'Picker cancellation did not stay local');
  assert.deepEqual(calls, []);
  const chooseRedPixel = () => js(`new Promise(resolve => {
    selectPhoto.click();
    window.dispatchEvent(new Event('blur'));
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = 'red'; ctx.fillRect(0, 0, 1, 1);
    canvas.toBlob(blob => {
      const data = new DataTransfer();
      data.items.add(new File([blob], 'private.png', {type: blob.type}));
      chooser.files = data.files;
      chooser.dispatchEvent(new Event('change'));
      resolve(true);
    });
  })`);
  await chooseRedPixel();
  await waitFor("$('#photo-close').textContent === 'Stop showing'");
  await click('#photo-close');
  await waitFor("sharing.open && selectPhoto.textContent === 'Retry stop'");
  assert(await js("photoStatus.textContent.includes('Back on the TV')"));
  assert(await js("sharing.scrollWidth <= sharing.clientWidth"));
  cancelStatus = 410; // TV Back won the race with our retry.
  await click('#photo-select');
  await waitFor('!sharing.open');
  assert.equal(chunks, 1);
  assert.deepEqual(calls.splice(0), [
    ['/api/v1/photo/offer', 'Bearer test-token', {width: 1, height: 1}],
    ['/api/v1/photo/status', 'Bearer test-token', {id: 'test-photo'}],
    ['/api/v1/photo/cancel', 'Bearer test-token', {id: 'test-photo'}],
    ['/api/v1/photo/cancel', 'Bearer test-token', {id: 'test-photo'}]
  ]);
  // Back before TV approval must cancel the offer without sending pixels.
  cancelStatus = 200;
  await click('#send-photo');
  await chooseRedPixel();
  await waitFor("photoStatus.textContent.includes('Waiting for TV approval') && photoStatus.textContent.includes('G20S')");
  wc.sendInputEvent({ type: 'keyDown', keyCode: 'Escape' });
  wc.sendInputEvent({ type: 'keyUp', keyCode: 'Escape' });
  await waitFor('!sharing.open');
  await new Promise(resolve => setTimeout(resolve, 850));
  assert.deepEqual(calls.splice(0), [
    ['/api/v1/photo/offer', 'Bearer test-token', {width: 1, height: 1}],
    ['/api/v1/photo/cancel', 'Bearer test-token', {id: 'test-photo'}]
  ]);
  assert.equal(chunks, 1);
  await click('#send-video');
  const chooseMP4 = fast => js(`{
    selectPhoto.click();
    const files = new DataTransfer();
    const bytes = new Uint8Array(98314);
    bytes.set([0,0,0,16,102,116,121,112]);
    bytes.set([0,0,0,16,...(${fast} ? [109,111,111,118] : [109,100,97,116])],16);
    files.items.add(new File([bytes], 'private.mp4', {type:'video/mp4'}));
    chooser.files = files.files;
    chooser.dispatchEvent(new Event('change'));
  }`);
  await chooseMP4(false);
  await waitFor("photoStatus.textContent.includes('fast-start') || photoStatus.textContent.includes('Waiting for TV approval')");
  assert.deepEqual(calls.splice(0), [], 'Unsupported phone video requested TV approval');
  assert(await js("!selectPhoto.disabled && sharing.scrollWidth <= sharing.clientWidth"));
  await js(`{
    const unreadable = new File([new Uint8Array(64)], 'offline.mp4', {type:'video/mp4'});
    unreadable.slice = () => { throw new DOMException('Unavailable', 'NotReadableError'); };
    sendFile(unreadable);
    true;
  }`);
  await waitFor("photoStatus.textContent.includes('Could not read the video') && !selectPhoto.disabled");
  // With a slow file provider, cancelling the dialog must also cancel the
  // future offer even if another video dialog opens before the read ends.
  await js(`{
    const original = Blob.prototype.arrayBuffer;
    Blob.prototype.arrayBuffer = function () {
      Blob.prototype.arrayBuffer = original;
      return new Promise(resolve => { window.finishRead = () => resolve(original.call(this)); });
    };
    true;
  }`);
  await chooseMP4(true);
  await waitFor("!!window.finishRead && selectPhoto.disabled");
  await click('#photo-close');
  await waitFor('!sharing.open');
  await click('#send-video');
  await js('finishRead()');
  await new Promise(resolve => setTimeout(resolve, 120));
  assert(await js("!transfer && !selectPhoto.disabled"));
  assert.deepEqual(calls.splice(0), []);
  await chooseMP4(true);
  await waitFor("photoStatus.textContent.includes('Waiting for TV approval') && photoStatus.textContent.includes('G20S')");
  assert.equal(videoBytes, 0);
  await waitFor("closePhoto.textContent === 'Stop video'");
  assert.equal(videoBytes, 98314);
  await click('#photo-close');
  await waitFor('!sharing.open');
  assert.deepEqual(calls.splice(0), [
    ['/api/v1/video/offer', 'Bearer test-token', {bytes: 98314}],
    ['/api/v1/video/status', 'Bearer test-token', {id: 'test-video'}],
    ['/api/v1/video/cancel', 'Bearer test-token', {id: 'test-video'}]
  ]);
  win.setContentSize(1100, 850);
  await waitFor('innerWidth === 1100 && $("#desktop-file")?.offsetWidth > 0');
  assert(await js('$("#desktop").getBoundingClientRect().left > $("nav").getBoundingClientRect().right && document.documentElement.scrollWidth <= innerWidth'));
  const finishPicker = () => js(`{
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array(20)], 'local.png', {type:'image/png'}));
    chooser.files = data.files;
    chooser.dispatchEvent(new Event('change'));
    true;
  }`);
  await click('#desktop-file');
  assert(await js("chooser.id === 'desktop-picker'"));
  await click('#power');
  await click('#cancel');
  await finishPicker();
  assert(!await js('sharing.open || reviewedFile'), 'Obsolete desktop picker opened review');
  await click('#desktop-file');
  await js("window.savedTestOwner = token; token = 'replacement-test-owner'; true");
  await finishPicker();
  await js("token = window.savedTestOwner; delete window.savedTestOwner");
  assert(!await js('sharing.open || reviewedFile'), 'Obsolete review opened after owner change');
  await click('#desktop-file');
  await js("window.dispatchEvent(new Event('blur'))");
  await finishPicker();
  await waitFor('sharing.open && selectPhoto.textContent === "Send photo" && document.activeElement === closePhoto');
  await click('#photo-close');
  await waitFor('!sharing.open && !reviewedFile');
  const drop = (count, fast) => js(`{
    const data = new DataTransfer();
    const bytes = new Uint8Array(98314);
    bytes.set([0,0,0,16,102,116,121,112]);
    bytes.set([0,0,0,16,...(${fast} ? [109,111,111,118] : [109,100,97,116])],16);
    for (let i=0; i<${count}; i++) data.items.add(new File([bytes], '<b>private</b>.mp4', {type:'video/mp4'}));
    $('#desktop-file').dispatchEvent(new DragEvent('drop', {dataTransfer:data, bubbles:true, cancelable:true}));
  }`);
  // A file read already in flight must not reopen an interrupted review.
  for (const fast of [true, false]) {
    const status = await js("desktopStatus.textContent");
    await js(`{
      const original = checkVideo;
      checkVideo = async file => {
        checkVideo = original;
        await new Promise(resolve => { window.completeRead = resolve; });
        return original(file);
      };
      true;
    }`);
    await drop(1, fast);
    await waitFor('!!window.completeRead');
    await click('#power');
    await click('#cancel');
    await js('completeRead(); delete window.completeRead');
    await waitFor('!desktopFile.disabled');
    assert(!await js('sharing.open || reviewedFile'), 'Obsolete review opened after power dialog');
    assert.equal(await js("desktopStatus.textContent"), status, 'Stale video error');
    assert.deepEqual(calls, []);
  }
  await drop(2, true);
  await waitFor('$("#desktop-status").textContent.includes("one file")');
  await drop(1, false);
  await waitFor('$("#desktop-status").textContent.includes("fast-start")');
  assert(!await js('sharing.open'));
  await drop(1, true);
  await waitFor('sharing.open && selectPhoto.textContent === "Send video"');
  assert(await js('photoStatus.textContent.includes("<b>private</b>") && !photoStatus.querySelector("b")'));
  await click('#photo-close');
  await waitFor('!sharing.open && !reviewedFile');
  assert.deepEqual(calls.splice(0), []);
  videoBytes = 0;
  await drop(1, true);
  await waitFor('sharing.open && !!reviewedFile');
  await js("window.savedTestOwner = token; token = 'replacement-test-owner'; selectPhoto.click(); true");
  assert(!await js('!!transfer'), 'Previous review started a transfer under another pairing');
  await js("token = window.savedTestOwner; delete window.savedTestOwner");
  await waitFor('!sharing.open && !reviewedFile');
  assert.deepEqual(calls, []);
  await drop(1, true);
  await waitFor('sharing.open');
  await click('#photo-select');
  await waitFor('photoStatus.textContent.includes("Waiting for TV approval")');
  assert.equal(videoBytes, 0);
  await waitFor("closePhoto.textContent === 'Stop video'");
  await click('#photo-close');
  await waitFor('!sharing.open');
  assert.equal(videoBytes, 98314);
  assert.deepEqual(calls.splice(0), [
    ['/api/v1/video/offer', 'Bearer test-token', {bytes: 98314}],
    ['/api/v1/video/status', 'Bearer test-token', {id: 'test-video'}],
    ['/api/v1/video/cancel', 'Bearer test-token', {id: 'test-video'}]
  ]);
  // After upload, uncertain status must not cancel the photo. The next
  // successful check restores the message. TV Back/expiry then returns 410.
  win.setContentSize(320, 568);
  await waitFor('innerWidth === 320');
  await click('#send-photo');
  photoChecks = ['receiving', 503, 'showing', 410];
  await chooseRedPixel();
  await waitFor("closePhoto.textContent === 'Stop showing'");
  await waitFor("photoStatus.textContent.includes('may still be visible')", 240);
  assert(await js("!closePhoto.disabled && sharing.scrollWidth <= sharing.clientWidth"));
  await waitFor("photoStatus.textContent.startsWith('Sent.')", 240);
  await waitFor("photoStatus.textContent.includes('Photo session ended') && closePhoto.textContent === 'Close'", 240);
  await click('#photo-close');
  await waitFor('!sharing.open');
  assert.equal(chunks, 2);
  assert.deepEqual(calls.splice(0), [
    ['/api/v1/photo/offer', 'Bearer test-token', {width: 1, height: 1}],
    ...Array(4).fill(['/api/v1/photo/status', 'Bearer test-token', {id: 'test-photo'}])
  ]);
  // Stop while a check is in flight. Deliver its reply late even though
  // the browser would normally abort it. It must not close a new dialog.
  await click('#send-photo');
  await chooseRedPixel();
  await waitFor("closePhoto.textContent === 'Stop showing'");
  await js(`{
    const original = window.fetch;
    window.fetch = (url, options) => {
      if (url !== '/api/v1/photo/status') return original(url, options);
      window.fetch = original;
      return new Promise(resolve => { window.lateReply = () => resolve(new Response(null, {status:410})); });
    };
    true;
  }`);
  await waitFor('!!window.lateReply', 240);
  await click('#photo-close');
  await waitFor('!sharing.open');
  await click('#send-video');
  await js('lateReply()');
  assert(await js("sharing.open && closePhoto.textContent === 'Cancel' && !transfer"));
  await click('#photo-close');
  await waitFor('!sharing.open');
  assert.equal(chunks, 3);
  assert.deepEqual(calls.splice(0), [
    ['/api/v1/photo/offer', 'Bearer test-token', {width: 1, height: 1}],
    ['/api/v1/photo/status', 'Bearer test-token', {id: 'test-photo'}],
    ['/api/v1/photo/cancel', 'Bearer test-token', {id: 'test-photo'}]
  ]);
  backgroundReads = false;
  revoked = true;
  await click('#check'); await expect('remote.state');
  assert(await js('!localStorage.length && $("main").hidden'));
  assert(await js('$("#device-id").hidden && !$("#device-id").textContent'));
  await js(`$('#code').value='https://other.invalid/#pair=wrong'; $('#pairing').requestSubmit()`);
  assert.deepEqual(calls, []);
  await js(`$('#code').value=location.origin+'/#pair=expired'; $('#pairing').requestSubmit()`);
  await waitFor('!pairing');
  assert.deepEqual(calls.shift(), ['/api/v1/pair', null, { code: 'expired' }]);
  assert(await js('$("#status").textContent.includes("expired")'));
  // The simulated 401 above is separate from choosing Forget while paired.
  revoked = false;
  await forgetPairing(win, js, click, waitFor, expect);
  console.log('Visus remote checks passed');
}
app.whenReady().then(run).then(() => app.quit(), error => { console.error(error); app.exit(1); });
