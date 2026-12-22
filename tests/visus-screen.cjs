// Only synthetic canvas pixels. Never invoke a real desktop, camera or microphone picker.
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
  const until = async check => {
    for (let i = 0; i < 140; i++) {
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
  await until(() => fs.existsSync('blue'));
  // Keep drawing: a single change between 4 Hz canvas samples can be missed.
  await js("setInterval(() => paint('blue'), 100)");
  await until(() => js("fixture.getVideoTracks()[0].readyState === 'ended'"));
}
app.whenReady().then(run).then(() => app.quit(), error => {
  console.error(error.message.split('#')[0]);
  app.exit(1);
});
