// Only synthetic canvas pixels. Never invoke a real desktop, camera or microphone picker.
require('node:child_process').execFileSync('python3', ['-I', '-B',
    __dirname + '/visus_display.py', '--check']);
const { app, BrowserWindow, session } = require('electron');
const fs = require('node:fs');
const assert = require('node:assert/strict');

async function run() {
  const link = fs.readFileSync('link', 'utf8');
  assert.match(link, /^https:\/\/127\.0\.0\.1:\d+\/#pair=/);
  const s = session.fromPartition('visus-screen');
  const cert = fs.readFileSync('cert', 'utf8').trim();
  s.setCertificateVerifyProc(({ hostname, certificate }, done) =>
    done(hostname === '127.0.0.1' && certificate.data.trim() === cert ? 0 : -2));
  s.setDisplayMediaRequestHandler((request, callback) => callback({}));
  const win = new BrowserWindow({ show: false, width: 1100, height: 800,
    webPreferences: { session: s, sandbox: true, backgroundThrottling: false } });
  const js = code => win.webContents.executeJavaScript(code);
  const until = async (check, attempts = 140) => {
    for (let i = 0; i < attempts; i++) {
      if (await check()) return;
      await new Promise(resolve => setTimeout(resolve, 40));
    }
    throw Error('Timed out waiting for screen fixture');
  };
  await win.loadURL(link);
  await until(() => fs.existsSync('ready'));
  await until(() => js('!!token'));
  await js(`{
    window.surface = document.createElement('canvas');
    surface.width = 960; surface.height = 540;
    window.paint = colour => {
      const ctx = surface.getContext('2d');
      ctx.fillStyle = colour;
      ctx.fillRect(0, 0, 960, 540);
    };
    window.requests = 0;
    window.holdChooser = false;
    navigator.mediaDevices.getDisplayMedia = async options => {
      requests++;
      if (options.audio !== false) throw Error('Audio requested');
      if (holdChooser) await new Promise(resolve => { window.finishChooser = resolve; });
      window.fixture = surface.captureStream(4);
      paint('red');
      return fixture;
    };
    $('#share-screen').click();
    true;
  }`);
  await until(() => js('sharing.open && !transfer && !closePhoto.disabled'));
  assert.equal(await js('requests'), 0);
  await js("closePhoto.click()");
  await until(() => fs.existsSync('retry'));
  await js("$('#share-screen').click()");
  await until(() => js('sharing.open && !selectPhoto.disabled'));
  assert.equal(await js('requests'), 0);
  await js("holdChooser = true; selectPhoto.click()");
  await until(() => js("!!window.finishChooser"));
  await js("closePhoto.click()");
  await until(() => js("!sharing.open"));
  await js("finishChooser()");
  await until(() => js("window.fixture?.getVideoTracks()[0].readyState === 'ended'"));
  await until(() => fs.existsSync('again'));
  await js("holdChooser = false; $('#share-screen').click()");
  await until(() => js('sharing.open && !selectPhoto.disabled'));
  await js("selectPhoto.click()");
  await until(() => js("requests === 2 && fixture.getVideoTracks()[0].readyState === 'live'"));
  fs.writeFileSync('capture', '');
  await until(() => fs.existsSync('corner'), 230);
  // Keep drawing: a single change between 4 Hz canvas samples can be missed.
  await js(`window.corner = setInterval(() => {
    const ctx = surface.getContext('2d');
    ctx.fillStyle = 'lime';
    ctx.fillRect(952, 532, 8, 8);
  }, 100)`);
  await until(() => fs.existsSync('blue'));
  await js("clearInterval(corner)");
  await js("setInterval(() => paint('blue'), 100)");
  await until(() => js("fixture.getVideoTracks()[0].readyState === 'ended'"));
  await until(() => js("!transfer && !stopping && !closePhoto.disabled"));
  await js("closePhoto.click()");

  // Drop only the test sender's requests. The OS and other apps stay online.
  await js(`{
    const send = window.fetch;
    window.fetch = (url, options) => {
      if (window.cut && url === '/api/v1/screen/chunk') {
        window.blocked = true;
        return new Promise((resolve, reject) => {
          options.signal.addEventListener('abort', () => reject(options.signal.reason), {once:true});
        });
      }
      if (window.cut && url === '/api/v1/screen/cancel') return Promise.reject(new TypeError('Offline'));
      return send(url, options);
    };
    true;
  }`);
  for (const mode of ['offline', 'stall']) {
    await until(() => fs.existsSync(mode));
    await js("$('#share-screen').click()");
    await until(() => js('sharing.open && !selectPhoto.disabled'));
    await js('selectPhoto.click()');
    await until(() => js("photoStatus.textContent.startsWith('Live')"));
    await js("window.blocked = false; window.cut = true");
    await until(() => js("window.blocked"));
    if (mode === 'offline') {
      const ended = await js("window.dispatchEvent(new Event('offline')); fixture.getVideoTracks()[0].readyState");
      assert.equal(ended, 'ended', 'Offline left capture active');
    }
    await until(() => js("fixture.getVideoTracks()[0].readyState === 'ended' && selectPhoto.textContent === 'Retry stop'"));
    assert(await js("photoStatus.textContent.includes('Capture stopped on this PC')"));
    await until(() => fs.existsSync(mode + '-expired'));
    const count = await js("requests");
    await js("window.cut = false; window.dispatchEvent(new Event('online'))");
    await new Promise(resolve => setTimeout(resolve, 750));
    assert.equal(await js("requests"), count);
    assert(await js("!transfer && fixture.getVideoTracks()[0].readyState === 'ended'"));
    await js("selectPhoto.click()");
    await until(() => js("!sharing.open && !stopping"));
    assert.equal(await js("requests"), count);
  }

  await until(() => fs.existsSync('revoke'));
  await js("$('#share-screen').click()");
  await until(() => js('sharing.open && !selectPhoto.disabled'));
  await js('selectPhoto.click()');
  await until(() => js("photoStatus.textContent.startsWith('Live')"));
  const count = await js("requests");
  fs.writeFileSync('presenting', '');
  await until(() => js("!token && !transfer && !sharing.open && fixture.getVideoTracks()[0].readyState === 'ended'"));
  assert(await js("!localStorage.getItem(storageKey) && $('main').hidden"));
  await js("window.dispatchEvent(new Event('online')); $('#share-screen').click()");
  assert.equal(await js("requests"), count);
  assert(await js("!transfer && !sharing.open"));
}
app.whenReady().then(run).then(() => app.quit(), error => {
  console.error(error.message.split('#')[0]);
  app.exit(1);
});
