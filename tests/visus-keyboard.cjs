// A blank, offline search field. Only test milestones leave this window.
require('node:child_process').execFileSync('python3', ['-I', '-B',
    __dirname + '/visus_display.py', '--check']);
const {app, BrowserWindow, session} = require('electron');
const fs = require('node:fs');
app.whenReady().then(async () => {
    session.defaultSession.webRequest.onBeforeRequest({urls: ['http://*/*', 'https://*/*']},
        (_, reply) => reply({cancel: true}));
    const win = new BrowserWindow({fullscreen: true, webPreferences: {sandbox: true}});
    await win.loadURL('data:text/html,' + encodeURIComponent(`
        <input type="search" autofocus>
        <iframe sandbox="allow-scripts" srcdoc="<button id='reject'>Reject</button><button id='accept'>Accept</button><button id='prefs'>Preferences</button>
            <script>
                setInterval(() => { if (document.activeElement?.id) parent.postMessage('focus-' + document.activeElement.id, '*'); }, 60);
                document.onclick = e => parent.postMessage('click-' + e.target.id, '*');
            </script>"></iframe>`));
    const page = win.webContents;
    await page.executeJavaScript(`
        const field = document.querySelector("input");
        window.frameStatus = "";
        window.onmessage = event => {
            if (event.source === frames[0] && window.frameStatus !== event.data.replace(/^focus-/, "click-"))
                window.frameStatus = event.data;
        };
        field.focus();
        window.edited = false;
        field.oninput = () => { window.edited = true; };
        window.submitted = false;
        field.onkeydown = event => { if (event.key === "Enter") window.submitted = true; };
        true;
    `);
    fs.writeFileSync('ready', '');
    setInterval(async () => {
        const status = await page.executeJavaScript(`
            window.submitted ? "unexpected-enter" :
            window.edited ? "unexpected-input" : window.frameStatus || "empty"
        `);
        fs.writeFileSync('state', status);
    }, 75);
}).catch(error => { console.error(error.message); app.exit(1); });
