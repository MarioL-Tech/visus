// Run from the repository root: python3 -I -B tests/visus_display.py navigation
require('node:child_process').execFileSync('python3', ['-I', '-B',
    __dirname + '/visus_display.py', '--check']);
const {app, BrowserWindow} = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const dir = fs.existsSync(path.join(__dirname, "../machines/visus")) ? "../machines/visus" : "../visus";
const consent = fs.readFileSync(path.join(__dirname, dir, "core/consent.js"), "utf8");
const navigationScript = fs.readFileSync(path.join(__dirname, dir, "core/navigation.js"), "utf8");
const script = consent + "\n" + navigationScript;

app.whenReady().then(async () => {
    const win = new BrowserWindow({width: 900, height: 600, show: true,
        webPreferences: {partition: "visus-navigation-test", sandbox: true}});
    const page = win.webContents;
    const html = `<style>main {display:grid; grid-template-columns:repeat(3,180px);gap:20px}
      main>* {height:80px}</style>
      <main tabindex="-1"><button id="a">A</button><button disabled>B</button>
      <button id="c">C</button><input id="input" value="text">
      <button style="opacity:0">Hidden</button>
      <div role="button" tabindex="-1" id="card" onclick="this.textContent='activated'">Card</div></main>`;
    await win.loadURL("data:text/html," + encodeURIComponent(html));
    await page.executeJavaScriptInIsolatedWorld(42, [{code: script}]);
    async function key(key, id, captured = true) {
        const result = await page.executeJavaScript(`(() => {
            const e = new KeyboardEvent('keydown', {key:${JSON.stringify(key)}, bubbles:true, cancelable:true});
            document.activeElement.dispatchEvent(e);
            return [document.activeElement.id, e.defaultPrevented];
        })()`);
        assert.deepEqual(result, [id, captured]);
    }
    await key("ArrowDown", "a");
    await key("ArrowRight", "c");
    await key("ArrowDown", "card");
    await key("Enter", "card");
    assert.equal(await page.executeJavaScript("document.querySelector('#card').textContent"), "activated");
    await key("ArrowLeft", "input");
    await key("ArrowRight", "input", false);
    await key("ArrowUp", "a");
    console.log("Directional navigation and activation passed");
    // Intercept the whole origin in memory. Never contact Spotify or use an account.
    const spotify = fs.readFileSync(path.join(__dirname, dir, "core/spotify.js"), "utf8");
    const login = fs.readFileSync(path.join(__dirname, dir, "core/login.js"), "utf8");
    const spotifyPage = `
      <style>body{margin:0}button,input,a{display:inline-block;padding:12px;margin:6px}</style>
      <div id="main"><div data-testid="root">
        <form role="search" onsubmit="event.preventDefault();window.submitted=true"><input type="search" id="query" value="one"></form>
        <nav><button id="unrelated">Settings</button></nav>
        <nav data-testid="left-sidebar"><a id="library" href="/playlist/1">Playlist</a></nav>
        <main><button>Install</button><a id="first" href="/album/1">First</a><a id="second" href="/album/2">Second</a></main>
        <footer data-testid="now-playing-bar"><button>Queue</button><button id="play" data-testid="control-button-playpause" disabled>Play</button></footer>
        <dialog><button id="dialogButton">Cancel</button></dialog>
      </div></div>`;
    page.session.protocol.handle("https", () => new Response(spotifyPage, {headers: {"Content-Type": "text/html"}}));
    await win.loadURL("https://open.spotify.com/");
    await page.executeJavaScriptInIsolatedWorld(42, [{code: [consent, login, navigationScript, spotify].join("\n")}]);
    const js = code => page.executeJavaScript(code);
    const buttons = '[...document.querySelectorAll("#visus-music button")]';
    const available = () => js(buttons + '.filter(b => !b.hidden).map(b => b.textContent)');
    const enter = name => js(buttons + '.find(b => b.textContent === "' + name + '").click(); document.activeElement.id');
    assert.deepEqual(await available(), ["Browse", "Search", "Library"]);
    await key("ArrowDown", "visus-browse");
    await key("ArrowLeft", "visus-browse");
    await key("ArrowDown", "visus-search");
    await key("ArrowUp", "visus-browse");
    await key("ArrowRight", "first");
    await key("ArrowLeft", "visus-browse");
    await key("ArrowRight", "first");
    await key("ArrowRight", "second");
    await key("Escape", "visus-browse");
    // Use real Chromium keyboard events to verify OK activates the rail button.
    page.focus();
    await js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
    page.debugger.attach();
    const ok = {key: "Enter", code: "Enter", windowsVirtualKeyCode: 13};
    await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type: "keyDown", text: "\r"});
    await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type: "keyUp"});
    for (let i = 0; i < 50 && await js("document.activeElement.id") !== "second"; i++)
        await new Promise(resolve => setTimeout(resolve, 20));
    assert.equal(await js("document.activeElement.id"), "second");
    page.debugger.detach();
    await js('document.querySelector("#second").remove()');
    await key("Escape", "visus-browse");
    assert.equal(await enter("Browse"), "first");
    assert.equal(await enter("Library"), "library");
    await key("Escape", "visus-library");
    assert.equal(await enter("Search"), "query");
    page.debugger.attach();
    const searchBoard = () => js('!!document.querySelector("#visus-search-keyboard")');
    await js(`document.querySelector("#query").value = "";
        document.querySelector("#query").oninput = () => {
            history.replaceState({}, "", "/search/q");
            document.querySelector("#first").textContent = "Result";
        };
        document.querySelector("#first").onclick = e => {e.preventDefault(); window.resultClicked = true}; true`);
    await browserKey("Enter", 13, "query");
    assert(await searchBoard(), "OK on Spotify search must open a keyboard");
    assert(await js(`(() => {
        const el = document.getElementById("visus-search-keyboard");
        const r = el.getBoundingClientRect();
        return r.top > innerHeight / 2 && r.bottom <= innerHeight &&
            document.elementFromPoint(innerWidth / 2, r.top + 10) === el;
    })()`), "Search keyboard should be visible in the lower half");
    await browserKey("Enter", 13, "query");
    assert.equal(await js("document.activeElement.value"), "q");
    assert(await searchBoard(), "Live search route updates must keep the keyboard");
    for (let i=0; i<3; i++) await browserKey("ArrowDown", 40, "query");
    for (let i=0; i<9; i++) await browserKey("ArrowRight", 39, "query");
    await browserKey("Enter", 13, "query");
    assert(!await searchBoard() && !await js("!!window.submitted"));
    await browserKey("ArrowDown", 40, "first");
    await browserKey("Enter", 13, "first");
    assert(await js("!!window.resultClicked"));
    await browserKey("ArrowUp", 38, "query");
    await browserKey("Enter", 13, "query");
    assert(await searchBoard());
    await browserKey("Escape", 27, "query");
    assert(!await searchBoard());
    await browserKey("Enter", 13, "query");
    await js('document.querySelector("#query").blur()');
    assert(!await searchBoard(), "Keyboard closed on focus loss");
    await js('document.querySelector("#query").focus()');
    page.debugger.detach();
    console.log("Spotify search OK, live typing, Done, result activation and Back passed");
    await key("ArrowRight", "query", false);
    await key("ArrowDown", "first");
    await key("ArrowUp", "query");
    await js('document.querySelector("dialog").showModal()');
    await key("Escape", "dialogButton", false);
    await js('document.querySelector("dialog").close(); document.querySelector("#play").disabled = false');
    await key("Escape", "visus-search");
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    assert.deepEqual(await available(), ["Browse", "Search", "Library", "Player"]);
    assert.equal(await enter("Player"), "play");
    await key("Escape", "visus-player");
    await key("Escape", "visus-player", false);
    await enter("Library");
    await js('document.querySelector("#library").closest("nav").hidden = true');
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    assert.deepEqual(await available(), ["Browse", "Search", "Player"]);
    await key("Escape", "visus-browse");
    await js(`document.querySelector("main").innerHTML =
        '<button>Filters</button><a id="album" href="/album/a">Album</a><button>More</button>' +
        '<a id="mix" href="/playlist/mix">Mix</a><button>Install</button>' +
        '<div data-testid="tracklist-row"><button id="song" data-testid="play-button">Play</button>' +
        '<a href="/artist/a">Artist</a><button>Menu</button></div>' +
        '<div data-testid="tracklist-row"><button hidden data-testid="play-button">Play</button>' +
        '<a id="title" href="/track/2">Title</a><a href="/artist/b">Artist</a></div>';
        document.querySelector("footer").innerHTML =
        '<button id="pause" data-testid="control-button-playpause">Pause</button>' +
        '<button>Shuffle</button><button id="next" data-testid="control-button-skip-forward">Next</button>' +
        '<button id="queue">Queue</button>'`);
    assert.equal(await enter("Browse"), "album");
    await key("ArrowRight", "mix");
    await key("ArrowRight", "mix");
    await key("ArrowDown", "song");
    await key("ArrowRight", "song");
    await key("ArrowDown", "title");
    // Desktop playlist between the library and Spotify's resizable panel.
    await js(`{
        const main = document.querySelector("main");
        const view = document.createElement("div");
        view.id = "main-view";
        main.replaceWith(view);
        view.append(main);
        view.insertAdjacentHTML("afterend", '<div id="right"><div aria-hidden="false">' +
            '<div style="width: 420px" id="slot"><a id="playing" href="/track/3">Now playing</a></div></div></div>');
        document.querySelector("#title").insertAdjacentHTML("afterend", '<button id="save">Save</button>');
        document.querySelector("#title").focus();
        document.querySelector("nav").insertAdjacentHTML("beforeend",
            '<div id="Desktop_LeftSidebar_Id"><div role="listbox">Library</div></div>');
    }`);
    await key("ArrowRight", "playing");
    await key("ArrowLeft", "title");
    await js('document.querySelector("#save").focus()');
    await key("ArrowRight", "playing");
    await key("ArrowLeft", "title");
    await js('document.querySelector("#slot").insertAdjacentHTML("beforeend", ' +
        '"<div id=queue data-testid=tracklist-row>Queue</div>")');
    await key("ArrowRight", "title");
    await js('document.querySelector("#queue").remove()');
    await js('document.querySelector("#right").hidden = true');
    await key("ArrowRight", "title");
    await js('document.querySelector("#right").hidden = false');
    // The named panel container may sit behind wrappers and expose an
    // album destination, not a /track/ title or an aria-hidden=false parent.
    await js(`{
        const slot = document.querySelector("#slot");
        slot.parentElement.removeAttribute("aria-hidden");
        slot.style.container = "panel-slot / size";
        slot.innerHTML = '<a href="/track/other">Related</a>' +
            '<div><a id="albumTitle" draggable="true" href="/album/3">Playing</a></div>';
        document.querySelector("#main-view").insertAdjacentHTML("afterend", "<div hidden></div>");
    }`);
    await key("ArrowRight", "albumTitle");
    await key("ArrowLeft", "title");
    await js('document.querySelector("#slot a").remove()');
    await key("ArrowRight", "albumTitle");
    await key("ArrowLeft", "title");
    await js('document.querySelector("#slot").parentElement.inert = true');
    await key("ArrowRight", "title");
    await js('document.querySelector("#slot").parentElement.inert = false');
    await js('document.querySelector("#Desktop_LeftSidebar_Id").remove()');
    await key("ArrowUp", "song");
    await key("Escape", "visus-browse");
    await key("ArrowDown", "visus-search");
    assert.equal(await enter("Player"), "pause");
    await key("ArrowRight", "next");
    await key("ArrowRight", "next");
    // Menu → Next field uses Tab to reach Spotify's native Queue button.
    // OK must not replay the previously selected Skip action.
    await js('window.actions = []; document.querySelector("footer").onclick = e => window.actions.push(e.target.id); true');
    page.debugger.attach();
    await browserKey("Tab", 9, "queue");
    await browserKey("Enter", 13, "queue");
    page.debugger.detach();
    assert.deepEqual(await js("window.actions"), ["queue"]);
    await key("Escape", "visus-player");
    await js(`document.querySelector("main").innerHTML = '<button>Merchandise</button>';
        document.querySelector("footer").innerHTML = '<button>Devices</button>'`);
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    assert.deepEqual(await available(), ["Search"]);
    await key("ArrowDown", "visus-search");
    await key("ArrowRight", "query");
    await key("ArrowDown", "query");
    await js(`document.querySelector("#main").insertAdjacentHTML("afterbegin",
        '<button id="login" data-testid="login-button">Sign in</button>')`);
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    await key("Escape", "visus-search");
    await key("ArrowDown", "visus-login");
    assert.match(await js('document.querySelector("#visus-music span").textContent'), /Sign in with Chrome/);
    const isolated = code => page.executeJavaScriptInIsolatedWorld(42, [{code}]);
    await isolated('window.requests = 0; window.visusLoginPrompt = payload => { if (payload === "") requests++; }; true');
    await js('document.querySelector("#visus-login").click()');
    assert.equal(await isolated("requests"), 0, "A page click cannot request Chrome");
    await key("Escape", "visus-login");
    page.debugger.attach();
    await browserKey("Enter", 13, "visus-login");
    assert.equal(await isolated("requests"), 1);
    page.debugger.detach();
    await key("ArrowRight", "login");
    await key("Escape", "visus-login");
    await js(`document.body.insertAdjacentHTML("beforeend",
        '<div id="onetrust-banner-sdk"><button id="reject">Reject</button><button id="accept">Accept</button></div>')`);
    await key("ArrowDown", "reject");
    await key("ArrowRight", "accept");
    // A three-column shelf, one narrow row and another shelf. Recreate
    // the original DOM asynchronously on Back, as a client router would.
    await js(`document.querySelector("#onetrust-banner-sdk").remove();
        const main = document.querySelector("main");
        const grid = (start, count) => '<section style="display:flex;gap:8px">' +
            Array.from({length:count}, (_,i) => '<div data-testid="home-card" style="width:145px;height:110px">' +
            '<a id="album' + (start+i) + '" href="/album/' + (start+i) + '">Album</a>' +
            '<button>More</button></div>').join("") + '</section>';
        const shelves = grid(1,3) + grid(4,1) + grid(5,3);
        main.innerHTML = shelves;
        main.onclick = event => {
            event.preventDefault();
            if (event.target.id !== "album7") return;
            history.pushState({}, "", "/album/7");
            main.innerHTML = '<button id="listen" data-testid="play-button">Play</button>';
        };
        window.addEventListener("popstate", () => {
            main.innerHTML = "";
            setTimeout(() => { main.innerHTML = shelves; }, 120);
        }, {once:true})`);
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    page.focus();
    page.debugger.attach();
    async function browserKey(key, windowsVirtualKeyCode, expected) {
        const params = {key, code:key, windowsVirtualKeyCode};
        for (const type of ["keyDown","keyUp"])
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...params, type,
                ...(type === "keyDown" && key === "Enter" ? {text:"\r"} : {})});
        for (let i=0; i<60 && await js("document.activeElement.id") !== expected; i++)
            await new Promise(resolve => setTimeout(resolve, 20));
        assert.equal(await js("document.activeElement.id"), expected, key);
    }
    await browserKey("ArrowRight", 39, "visus-browse");
    await browserKey("Enter", 13, "album1");
    await browserKey("ArrowRight", 39, "album2");
    await browserKey("ArrowRight", 39, "album3");
    await browserKey("ArrowDown", 40, "album4");
    await browserKey("ArrowDown", 40, "album7");
    await browserKey("ArrowUp", 38, "album4");
    await browserKey("ArrowUp", 38, "album3");
    await browserKey("ArrowDown", 40, "album4");
    await browserKey("ArrowDown", 40, "album7");
    assert(await js('document.activeElement.parentElement.hasAttribute("data-visus-entry")'));
    await browserKey("Enter", 13, "listen");
    await browserKey("ArrowDown", 40, "listen");
    await browserKey("Escape", 27, "album7");
    await browserKey("ArrowLeft", 37, "album6");
    await browserKey("ArrowLeft", 37, "album5");
    await browserKey("ArrowLeft", 37, "visus-browse");
    await browserKey("ArrowRight", 39, "album5");
    // Spotify's real React grid can redirect DOM focus to the end of
    // the shelf. Highlight a logical card and activate only its own link.
    await js(`main.setAttribute("role", "grid");
        main.addEventListener("focusin", () => document.querySelector("#unrelated").focus());
        main.onclick = event => { event.preventDefault(); window.chosen = event.target.id; }; true`);
    await browserKey("ArrowRight", 39, "");
    assert.equal(await js('document.querySelector("[data-visus-entry] a").id'), "album6");
    await browserKey("Enter", 13, "");
    assert.equal(await js("window.chosen"), "album6");
    await browserKey("ArrowUp", 38, "");
    assert.equal(await js('document.querySelector("[data-visus-entry] a").id'), "album4");
    await browserKey("ArrowLeft", 37, "visus-browse");
    page.debugger.detach();
    console.log("Spotify TV shelves, column memory, sidebar and route restoration passed");
    // A search result can open a playlist and rebuild its shelf on Back.
    // A replacement search field must still be reachable above that shelf.
    await js(`document.querySelector("main").outerHTML = '<main></main>';
        history.replaceState({}, "", "/search/q");
        const results = '<div data-testid="carousel-scroller" role="presentation"><div role="presentation">' +
            '<div role="listbox"><div role="option" tabindex="0" id="filter">All</div></div></div></div>' +
            '<section style="display:flex;gap:12px">' +
            ['album','playlist'].map((kind,i) =>
              '<div data-encore-id="card" style="width:160px;padding:8px">' +
              '<img alt="" style="display:block;width:144px;height:144px;background:teal">' +
              '<a style="margin:0;padding:0;font-size:16px" id="result'+i+'" href="/'+kind+'/'+i+'">'+kind+'</a></div>'
            ).join('') + '</section>';
        const resultArea = document.querySelector("main");
        resultArea.innerHTML = results;
        resultArea.onclick = e => {
            e.preventDefault();
            if (e.target.id !== "result1") return;
            history.pushState({}, "", "/playlist/1");
            resultArea.innerHTML = '<div data-testid="tracklist-row"><a id="track" href="/track/1">Track</a>' +
                '<a href="/artist/1">Artist</a></div>';
        };
        window.addEventListener("popstate", () => { resultArea.innerHTML = results; }, {once:true}); true`);
    await js('document.querySelector("#filter").focus()');
    assert.equal(await isolated('window.visusMusicMove(document.activeElement, "ArrowDown")'), false);
    await js('document.querySelector("#filter").blur()');
    assert.equal(await enter("Search"), "query");
    await js('document.querySelector("form").insertAdjacentHTML("beforeend", ' +
        '"<div id=suggestions role=listbox><div role=option>Suggestion</div></div>")');
    assert.equal(await isolated('window.visusMusicMove(document.activeElement, "ArrowDown")'), false);
    await js('document.querySelector("#suggestions").remove()');
    page.debugger.attach();
    await browserKey("Enter", 13, "query");
    assert(await searchBoard());
    await browserKey("Escape", 27, "query");
    await js('document.querySelector("#query").replaceWith(document.querySelector("#query").cloneNode())');
    await browserKey("ArrowDown", 40, "result0");
    await browserKey("ArrowRight", 39, "result1");
    await browserKey("Enter", 13, "track");
    await browserKey("Escape", 27, "result1");
    await browserKey("ArrowUp", 38, "query");
    await browserKey("ArrowDown", 40, "result1");
    await js(`document.querySelector("#main-view").insertAdjacentHTML("beforebegin",
        '<div id="Desktop_LeftSidebar_Id" style="--left-sidebar-width:400;width:calc(var(--left-sidebar-width) * 1px)"></div>')`);
    for (const [width, height, scale] of [[1280,720,1.125],[1920,1080,1.5],[3840,2160,3]]) {
        await page.debugger.sendCommand("Emulation.setDeviceMetricsOverride",
            {width, height, deviceScaleFactor:1, mobile:false});
        await js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
        const metrics = await js(`(() => {
            const card = document.querySelector("[data-visus-entry]");
            const link = card.querySelector("a");
            return [innerWidth, card.querySelector("img").getBoundingClientRect().width,
                    link.getBoundingClientRect().height, getComputedStyle(card).outlineColor,
                    document.querySelectorAll("[data-visus-entry]").length];
        })()`);
        assert.equal(metrics[0], width);
        assert(metrics[1] >= 144 * scale && metrics[2] >= 16 * scale, JSON.stringify(metrics));
        assert.deepEqual(metrics.slice(3), ["rgb(131, 247, 209)", 1]);
        const panelWidth = await js('document.querySelector("#slot").getBoundingClientRect().width');
        assert(panelWidth >= width * .23 && panelWidth <= width * .27, String(panelWidth));
        const library = await js(`(() => {
            const left = document.querySelector("#Desktop_LeftSidebar_Id");
            const view = document.querySelector("#main-view");
            const size = () => left.getBoundingClientRect().width;
            const docked = size();
            left.style.setProperty("--left-sidebar-width", "72");
            const collapsed = size();
            left.style.setProperty("--left-sidebar-width", "400");
            view.inert = true;
            const expanded = size();
            view.inert = false;
            return [docked, collapsed, expanded];
        })()`);
        assert(Math.abs(library[0] - width * .22) < 1, JSON.stringify(library));
        assert.deepEqual(library.slice(1), [72 * scale, 400 * scale]);
    }
    await js('document.querySelector("#Desktop_LeftSidebar_Id").remove()');
    await page.debugger.sendCommand("Emulation.clearDeviceMetricsOverride");
    // The same album may appear twice, e.g. in Top results and Albums.
    await js('document.querySelector("#result0").href = "/playlist/1"');
    await browserKey("Enter", 13, "track");
    await js('window.addEventListener("popstate", () => { resultArea.innerHTML = results.replace("/album/0", "/playlist/1"); }, {once:true})');
    await browserKey("Escape", 27, "result1");
    page.debugger.detach();
    console.log("Spotify search return, field replacement and TV focus at 720p, 1080p and 4K passed");
    // Signed-in list mode: Spotify uses a full-row action instead of a link.
    await js(`{
        const nav = document.querySelector('[data-testid="left-sidebar"]');
        nav.hidden = false;
        nav.id = "Desktop_LeftSidebar_Id";
        nav.innerHTML = '<button>Create</button><div role="grid">' + [1,2,3].map(i => {
            const label = "listrow-title-spotify:playlist:" + i;
            return '<div role="row" aria-rowindex="' + i + '"><div role="gridcell">' +
                '<div role="group" aria-labelledby="' + label + '">' +
                '<div role="button" tabindex="-1" aria-labelledby="' + label + ' subtitle" ' +
                (i === 2 ? 'aria-disabled="true"' : '') + ' style="height:42px">Open</div>' +
                '<span id="' + label + '">Playlist</span><button>More</button></div></div></div>';
        }).join("") + '</div>';
        window.libraryClicks = [];
        nav.onclick = e => {
            window.libraryClicks.push(e.target.getAttribute("aria-labelledby"));
            history.pushState({}, "", "/playlist/3");
            document.querySelector("main").innerHTML = '<a href="/track/3" id="inside">Track</a>';
        };
        true;
    }`);
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    assert((await available()).includes("Library"));
    await key("Escape", "visus-search");
    await key("ArrowDown", "visus-library");
    await key("ArrowRight", "");
    const libraryIndex = () => js('document.querySelector("[data-visus-entry]")?.closest("[role=row]")?.ariaRowIndex');
    assert.equal(await libraryIndex(), "1");
    await key("ArrowDown", "");
    assert.equal(await libraryIndex(), "3");
    assert.deepEqual(await js("libraryClicks"), []);
    await key("Enter", "");
    await js('new Promise(resolve => setTimeout(resolve, 300))');
    assert.deepEqual(await js("libraryClicks"), ["listrow-title-spotify:playlist:3 subtitle"]);
    assert.equal(await js("document.activeElement.id"), "inside");
    await key("Escape", "inside");
    await js('new Promise(resolve => setTimeout(resolve, 350))');
    assert.equal(await libraryIndex(), "3");
    await key("ArrowLeft", "visus-library");
    console.log("Spotify signed-in library rows, activation and Back passed");
    await js('document.querySelector("#main").remove()');
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    assert.equal(await js('document.querySelector("#visus-music") === null'), true);
    console.log("Spotify sections, Back, dynamic availability and dialog handling passed");
    // The compact player has multiple carousels under #main but no
    // desktop root or main tag. Only music cards should enter Browse.
    await js(`{
        const row = n => '<div data-testid="carousel-mwp">' +
            [n,n+1].map(i => '<div style="display:inline-block" data-testid="home-card" role="group">' +
            '<a id="compact'+i+'" href="/track/'+i+'">Track</a></div>').join("") + '</div>';
        document.body.innerHTML = '<div id="main"><button data-testid="preview-menu-button">Preview</button><a href="/album/extra">Outside</a>' +
            row(1) + row(3) + '</div><div id="onetrust-banner-sdk"><button id="choice">Preferences</button></div>';
    }`);
    await js('new Promise(resolve => setTimeout(resolve, 500))');
    await key("ArrowDown", "choice");
    await js('document.querySelector("#onetrust-banner-sdk").remove()');
    page.debugger.attach();
    await browserKey("ArrowRight", 39, "visus-browse");
    await browserKey("Enter", 13, "compact1");
    await browserKey("ArrowRight", 39, "compact2");
    await browserKey("ArrowDown", 40, "compact4");
    await browserKey("Escape", 27, "visus-browse");
    await browserKey("ArrowDown", 40, "visus-login");
    await browserKey("Enter", 13, "visus-login");
    assert.equal(await isolated("requests"), 2);
    page.debugger.detach();
    console.log("Spotify compact layout: consent priority, first arrow and multiple shelves passed");
    // Exercise Chromium's default navigation, not just a canceled click.
    // The logical grid activates its link with click(); ordinary results
    // have real DOM focus and follow the link natively on Enter.
    {
        const requests = [], commits = [];
        const record = () => {
            const dest = new URL(page.getURL()).pathname;
            if (dest !== "/") commits.push(dest);
        };
        page.on("did-navigate", record);
        page.session.protocol.unhandle("https");
        page.session.protocol.handle("https", request => {
            const dest = new URL(request.url).pathname;
            if (dest === "/favicon.ico") return new Response(null, {status:204});
            if (dest !== "/") requests.push(dest);
            return new Response(dest === "/" ? spotifyPage : "<p id=landing>Fictional details</p>",
                {headers: {"Content-Type":"text/html"}});
        });
        const clicks = () => js('JSON.parse(sessionStorage.getItem("clicks"))');
        const paint = () => js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
        async function resultOK(held = false) {
            for (const repeat of held ? [false, true, true] : [false])
                await page.debugger.sendCommand("Input.dispatchKeyEvent",
                    {...ok, type:"keyDown", autoRepeat:repeat, text:"\r"});
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
        }
        for (const grid of [false, true]) {
            for (const mode of ["unchanged", "changed", "outside", "tab", "pointer"]) {
                const label = (grid ? "logical" : "native") + " " + mode;
                requests.length = commits.length = 0;
                await win.loadURL("https://open.spotify.com/");
                await page.executeJavaScriptInIsolatedWorld(42,
                    [{code: [consent, login, navigationScript, spotify].join("\n")}]);
                await js(`{
                    const query = document.querySelector("#query");
                    query.value = "";
                    query.oninput = () => history.replaceState({}, "", "/search/q");
                    const main = document.querySelector("main");
                    if (${grid}) {
                        main.setAttribute("role", "grid");
                        main.style.display = "flex";
                        for (const a of main.querySelectorAll("a")) {
                            const card = document.createElement("div");
                            card.dataset.encoreId = "card";
                            main.append(card);
                            card.append(a);
                        }
                    }
                    document.querySelector("footer button").id = "queue";
                    window.original = document.querySelector("#first");
                    sessionStorage.setItem("clicks", "[]");
                    document.addEventListener("click", e => {
                        if (!e.target.matches("main a,#queue")) return;
                        const log = JSON.parse(sessionStorage.getItem("clicks"));
                        log.push([e.target.id, e.target.getAttribute("href"), e.isTrusted, e.defaultPrevented]);
                        sessionStorage.setItem("clicks", JSON.stringify(log));
                    });
                    true;
                }`);
                page.focus();
                await paint();
                assert.equal(await enter("Search"), "query");
                page.debugger.attach();
                await browserKey("Enter", 13, "query");
                await browserKey("Enter", 13, "query");
                for (let i=0; i<3; i++) await browserKey("ArrowDown", 40, "query");
                for (let i=0; i<9; i++) await browserKey("ArrowRight", 39, "query");
                await browserKey("Enter", 13, "query");
                assert(!await searchBoard() && await js('query.value === "q" && !window.submitted'));
                await browserKey("ArrowDown", 40, grid ? "" : "first");
                const selection = () => js(`[document.activeElement === original,
                    document.querySelector("#first") === original,
                    document.querySelector("[data-visus-entry]")?.contains(original),
                    original.textContent, original.getBoundingClientRect().toJSON()]`);
                const initial = await selection();
                assert.deepEqual(initial.slice(0,4), [!grid, true, true, "First"], label);
                if (mode !== "unchanged") {
                    await js('original.href = "' + (mode === "outside" ? "/other" : "/album/3") + '"');
                    await paint();
                    assert.deepEqual(await selection(), initial, label);
                    await resultOK(true);
                    await resultOK();
                    await new Promise(resolve => setTimeout(resolve, 120));
                    assert.deepEqual(await clicks(), [], label);
                    assert.deepEqual(requests, [], label);
                    assert.deepEqual(commits, [], label);
                    assert.deepEqual(await selection(), initial, label);
                }
                if (mode === "outside") {
                    // Once observed, restoring the href alone is not re-selection.
                    await js('original.href = "/album/1"');
                    await resultOK();
                    await paint();
                    assert.deepEqual(await clicks(), []);
                } else if (mode === "tab" || mode === "pointer") {
                    if (mode === "tab") {
                        for (let i=0; i<8 && !await js('document.activeElement.id === "queue"'); i++)
                            for (const type of ["keyDown","keyUp"])
                                await page.debugger.sendCommand("Input.dispatchKeyEvent",
                                    {key:"Tab", code:"Tab", windowsVirtualKeyCode:9, type});
                    } else {
                        const pos = await js(`(() => {
                            const r = document.querySelector("#queue").getBoundingClientRect();
                            return {x:r.x + 5, y:r.y + 5};
                        })()`);
                        for (const type of ["mousePressed","mouseReleased"])
                            await page.debugger.sendCommand("Input.dispatchMouseEvent", {...pos,type,button:"left",clickCount:1});
                    }
                    assert(await js('document.activeElement.id === "queue" && !document.querySelector("[data-visus-entry]")'));
                    await browserKey("Enter", 13, "queue");
                    assert.deepEqual(await clicks(), Array(mode === "tab" ? 1 : 2).fill(["queue",null,true,false]));
                } else {
                    if (mode === "changed") {
                        await browserKey("ArrowRight", 39, grid ? "" : "second");
                        assert(await js('document.querySelector("[data-visus-entry]").contains(second)'));
                        await browserKey("ArrowLeft", 37, grid ? "" : "first");
                        assert.deepEqual(await selection(), initial);
                    }
                    const dest = mode === "changed" ? "/album/3" : "/album/1";
                    await resultOK();
                    for (let i=0; i<80 && !commits.length; i++) await new Promise(r => setTimeout(r, 20));
                    assert.deepEqual(await clicks(), [["first",dest,!grid,false]], label);
                    assert.deepEqual(requests, [dest], label);
                    assert.deepEqual(commits, [dest], label);
                    assert(await js('!!document.querySelector("#landing")'));
                }
                if (["outside","tab","pointer"].includes(mode)) {
                    assert.deepEqual(requests, []);
                    assert.deepEqual(commits, []);
                }
                page.debugger.detach();
                console.log("Spotify result", label, "passed", commits);
            }
        }
        page.removeListener("did-navigate", record);
    }
    // Test only synthetic login forms. No account, outgoing requests,
    // credential storage or real submission.
    page.session.protocol.unhandle("https");
    page.session.protocol.handle("https", () => new Response(`
        <form onsubmit="event.preventDefault(); window.submitted=true">
        <input id="username" autocomplete="username"><button id="continue">Continue</button>
        <input id="masked" type="password"><input id="code" autocomplete="one-time-code"></form>
        <button id="away">Other</button>`, {headers: {"Content-Type":"text/html"}}));
    const board = () => js('!!document.querySelector("#visus-login-keyboard")');
    async function clickUsername() {
        const pos = await js(`(() => {
            const r = document.querySelector("#username").getBoundingClientRect();
            return {x:r.x + 5, y:r.y + 5};
        })()`);
        for (const type of ["mousePressed","mouseReleased"])
            await page.debugger.sendCommand("Input.dispatchMouseEvent", {...pos, type, button:"left", clickCount:1});
    }
    for (const url of ["https://accounts.spotify.com.example.org/en/login",
            "https://www.netflix.com.example.org/login",
            "https://www.netflix.com/at-en/login/challenge",
            "https://www.netflix.com/payment",
            "https://www.netflix.com/browse",
            "https://accounts.google.com.example.org/v3/signin/identifier",
            "https://accounts.google.com/v3/signin/identifier",
            "https://accounts.google.com/v3/signin/challenge/pwd",
            "https://accounts.google.com/signin/v2/challenge/ipp",
            "https://accounts.google.com/signin/oauth/consent",
            "https://accounts.google.com/v3/signin/identifier-extra",
            "https://accounts.spotify.com/en/profile","https://accounts.spotify.com/de/login"]) {
        await win.loadURL(url);
        await page.executeJavaScriptInIsolatedWorld(42, [{code: consent + "\n" + login}]);
        const enabled = url.endsWith("/de/login");
        assert.equal(await js('document.documentElement.hasAttribute("data-visus-login")'), enabled);
        if (!enabled) {
            page.focus();
            page.debugger.attach();
            await clickUsername();
            await browserKey("Enter", 13, "username");
            assert(!await board());
            assert(await js("!!window.submitted"), "Dummy form retained its own Enter handling");
            page.debugger.detach();
        }
    }
    page.focus();
    await js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
    page.debugger.attach();
    const codes = {Enter:13, Escape:27, ArrowDown:40, ArrowUp:38, ArrowLeft:37, ArrowRight:39};
    async function typeKeys(id, ...keys) {
        for (const key of keys) await browserKey(key, codes[key], id);
    }
    assert.equal(await js("document.activeElement.id"), "username");
    assert(await js('document.activeElement.hasAttribute("data-visus-login-focus")'));
    await typeKeys("username","Enter");
    assert(await board());
    await typeKeys("username","Enter","ArrowDown","ArrowDown","ArrowDown","Enter",
        "ArrowUp","ArrowUp","ArrowUp","Enter","ArrowDown","ArrowDown","ArrowDown",
        "ArrowRight","Enter","Escape");
    assert.equal(await js('document.activeElement.value'), "q@q.");
    assert(!await board());
    await typeKeys("username","Enter","ArrowDown","ArrowDown","ArrowDown",
        ...Array(8).fill("ArrowRight"),"Enter","ArrowLeft","Enter",
        ...Array(7).fill("ArrowLeft"),"ArrowUp","ArrowUp","ArrowUp","Enter",
        "ArrowDown","ArrowDown","ArrowDown",...Array(9).fill("ArrowRight"),"Enter");
    assert.equal(await js('document.activeElement.value'), "q@q!");
    assert(!await board());
    await typeKeys("continue","ArrowDown");
    assert(await js('document.activeElement.hasAttribute("data-visus-login-focus")'));
    await typeKeys("username","ArrowUp");
    await typeKeys("continue","ArrowDown");
    await typeKeys("masked","ArrowDown","Enter","ArrowDown","ArrowDown","ArrowDown",
        ...Array(6).fill("ArrowRight"),"Enter",...Array(6).fill("ArrowLeft"),
        "ArrowUp","ArrowUp","ArrowUp","Enter");
    assert.equal(await js('document.activeElement.type + ":" + document.activeElement.value'), "password:Q");
    await js('document.querySelector("#away").focus()');
    assert(!await board());
    await typeKeys("code","ArrowUp","Enter","Enter","ArrowRight","Enter","Escape");
    assert.equal(await js('document.activeElement.value'), "12");
    await js('document.activeElement.blur()');
    await typeKeys("username", "Enter");
    assert(await board(), "OK should recover from lost focus");
    await js('document.activeElement.dispatchEvent(new FocusEvent("focusout", {bubbles:true}))');
    assert(await board(), "Keep the keyboard when the same input stays active");
    // Provider validation can blur the field without focusing another
    // element. The next OK must open a fresh board, never type a stale key.
    await typeKeys("username", "ArrowRight");
    await js('document.activeElement.blur()');
    assert(await js("document.activeElement === document.body"));
    assert(!await board(), "Blur must release the keyboard");
    assert(!await js('document.querySelector("[data-visus-login-focus]")'));
    await typeKeys("username", "Enter");
    assert(await board(), "One OK reopens after losing focus while typing");
    assert.equal(await js("document.activeElement.value"), "q@q!");
    assert(!await js("!!window.submitted"));
    await typeKeys("username", "Escape");
    await js('document.querySelector("#username").click()');
    assert(!await board(), "A page-generated click cannot open the keyboard");
    await clickUsername();
    assert(await board(), "Air mouse click should open the keyboard");
    await typeKeys("username", "Escape");
    // A transformed page body can position fixed children below the viewport.
    // Test the painted selection, not just the presence of the keyboard host.
    await js('document.body.style.cssText = "transform:translateZ(0);min-height:220vh"');
    for (let attempt = 0; attempt < 2; attempt++) {
        await typeKeys("username", "Enter");
        assert(await board());
        const visibleBoard = await js(`(() => {
            const el = document.getElementById("visus-login-keyboard");
            const r = el.getBoundingClientRect();
            return r.top >= 0 && r.bottom <= innerHeight && r.height > innerHeight / 3 &&
                document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === el;
        })()`);
        assert(visibleBoard, "Spotify keyboard must be on screen and unobscured");
        // Compositing can lag behind layout. Sample only the offline fixture.
        const selection = Buffer.from([0xff, 0xec, 0xbc, 0xff]); // #bcecff in BGRA
        let painted = false;
        for (let frame = 0; frame < 10 && !painted; frame++) {
            await js("new Promise(r => requestAnimationFrame(() => r(true)))");
            painted = (await page.capturePage()).toBitmap().includes(selection);
        }
        assert(painted, "Selected key must be painted");
        await typeKeys("username", "Escape");
        assert(!await board());
    }
    await js('document.body.removeAttribute("style")');
    console.log("Spotify keyboard displayed, closed and reopened on a transformed page");
    await js(`document.querySelector("form").innerHTML =
        '<input type="text" autocomplete="email" id="email"><button>Continue</button>'`);
    await typeKeys("email", "Enter");
    assert(await board(), "Email autocomplete on a text field");
    await js(`document.body.insertAdjacentHTML("beforeend",
        '<section id="cookie-banner" style="position:fixed;bottom:40px;left:40%">' +
        '<button id="decline">Reject</button><button id="allow">Accept</button></section>');
        window.chosen = [];
        document.querySelector("#cookie-banner").onclick = e => window.chosen.push(e.target.id);
        true`);
    assert(!await board(), "Late consent must uncover the provider controls");
    await typeKeys("decline", "Enter");
    await typeKeys("allow", "ArrowRight");
    assert.deepEqual(await js("window.chosen"), []);
    await typeKeys("decline", "ArrowLeft", "Enter");
    assert.deepEqual(await js("window.chosen"), ["decline"]);
    await js('document.querySelector("#cookie-banner").remove(); document.querySelector("#email").focus()');
    await typeKeys("email", "Enter");
    assert(await board(), "Login keyboard can reopen after consent");
    await js(`document.body.insertAdjacentHTML("beforeend",
        '<section id="cookie-consent" style="display:none"><button id="agree">Accept</button></section>');
        document.querySelector("#agree").onclick = e => window.chosen.push(e.target.id);
        true`);
    assert(await board(), "A hidden prompt must not interrupt typing");
    await js('document.querySelector("#cookie-consent").style.display = "block"');
    assert(!await board());
    await typeKeys("agree", "Enter");
    assert.deepEqual(await js("window.chosen"), ["decline"]);
    await typeKeys("agree", "Enter");
    assert.deepEqual(await js("window.chosen"), ["decline", "agree"]);
    await js('document.querySelector("#cookie-consent").remove(); document.querySelector("#email").focus()');
    await js('document.body.insertAdjacentHTML("beforeend", "<dialog open>Consent</dialog>")');
    await typeKeys("email", "ArrowDown");
    await js('document.activeElement.blur()');
    await typeKeys("", "Enter");
    assert(!await board());
    assert.equal(await js("!!window.submitted"), false);
    page.debugger.detach();
    console.log("Spotify login: focus recovery, pointer, email, password, code and dialog checks passed");
    console.log("Google login and consent pages excluded from the Visus keyboard");
    // Match the localized Netflix sign-in form without visiting the service.
    await win.loadURL("https://www.netflix.com/at-en/login");
    await js(`document.body.innerHTML = '<form><input id="email" type="text" name="userLoginId" autocomplete="email">' +
        '<input id="pass" type="password" name="password"><button id="submit">Continue</button></form>' +
        '<div id="onetrust-banner-sdk"><button id="choice">Preferences</button></div>';
        document.querySelector("form").onsubmit = e => { e.preventDefault(); window.submitted = true; }; true;`);
    const navigation = fs.readFileSync(path.join(__dirname, dir, "core/navigation.js"), "utf8");
    await page.executeJavaScriptInIsolatedWorld(42, [{code:[consent, login, navigation].join("\n")}]);
    page.focus();
    page.debugger.attach();
    await typeKeys("choice", "ArrowDown");
    assert(!await board());
    await js('document.querySelector("#onetrust-banner-sdk").remove()');
    await typeKeys("email", "Enter", "ArrowRight", "Enter", "Escape");
    assert(await js('document.activeElement.value === "w"'));
    assert(!await board());
    await typeKeys("pass", "ArrowDown", "Enter", "Enter", "Escape");
    assert(await js('document.activeElement.type === "password" && document.activeElement.value.length === 1'));
    await typeKeys("submit", "ArrowDown");
    assert(!await js("window.submitted"));
    await typeKeys("pass", "ArrowUp", "Enter");
    assert(await board());
    await js('history.pushState({}, "", "/browse")');
    assert(!await board());
    assert(!await js('document.documentElement.hasAttribute("data-visus-login")'));
    await js('history.pushState({}, "", "/login"); document.querySelector("#email").focus()');
    await typeKeys("email", "Enter");
    assert(await board());
    await typeKeys("email", "Escape");
    assert(!await js("window.submitted"));
    page.debugger.detach();
    console.log("Netflix login: consent priority, localized fields, masking, Back and route exit passed");
    await js(`history.pushState({}, "", "/browse");
        document.body.innerHTML = '<form class="searchInput"><input id="query" type="text" name="searchInput"></form>' +
            '<a id="result" style="display:block;margin-top:40px" href="/watch/123">Result</a>';
        document.querySelector("form").onsubmit = e => { e.preventDefault(); window.submitted = true; };
        document.querySelector("#query").oninput = () => history.replaceState({}, "", "/search?q=test");
        document.querySelector("#query").focus()`);
    page.debugger.attach();
    await typeKeys("query", "Enter");
    assert(await searchBoard(), "Netflix catalog search should open with OK");
    await typeKeys("query", "Enter", "ArrowRight", "Enter");
    assert(await searchBoard() && await js('document.activeElement.value === "qw"'));
    await typeKeys("query", "Escape");
    assert(!await searchBoard() && !await js("window.submitted"));
    await typeKeys("result", "ArrowDown");
    await js('document.querySelector("#query").focus()');
    await typeKeys("query", "Enter");
    assert(await searchBoard());
    await js('document.querySelector("#query").inputMode = "numeric"');
    assert(!await searchBoard(), "Numeric input must stay native");
    await typeKeys("query", "Enter");
    assert(!await searchBoard() && await js("window.submitted"));
    await js('document.querySelector("#query").removeAttribute("inputmode"); window.submitted = false');
    await typeKeys("query", "Enter");
    assert(await searchBoard());
    await js('document.body.insertAdjacentHTML("beforeend", "<div role=dialog>Choose a profile</div>")');
    assert(!await searchBoard());
    await js('document.querySelector("[role=dialog]").remove()');
    await typeKeys("query", "Enter");
    assert(await searchBoard());
    await js('history.pushState({}, "", "/payment")');
    assert(!await searchBoard());
    await typeKeys("query", "Enter");
    assert(!await searchBoard() && await js("window.submitted"));
    page.debugger.detach();
    console.log("Netflix catalog search, live routing, Back, results and route exclusion passed");
    // Only these in-memory pages receive consent clicks. Start with a
    // focused background button to catch accidental activation behind a banner.
    for (const [host, id] of Object.entries({
        "www.netflix.com":"onetrust-banner-sdk", "www.primevideo.com":"sp-cc",
        "www.disneyplus.com":"onetrust-pc-sdk", "www.joyn.at":"cookie-banner",
        "open.spotify.com":"onetrust-banner-sdk", "accounts.spotify.com":"onetrust-banner-sdk"
    })) {
        await win.loadURL("https://" + host + "/en/login");
        await js(`document.body.innerHTML = '<button id="outside">Behind</button>';
            document.querySelector("#outside").focus();
            window.actions = [];
            document.addEventListener("click", e => window.actions.push(e.composedPath()[0].id));`);
        const adapter = host === "accounts.spotify.com" ? consent + "\n" + login :
            host === "open.spotify.com" ? script + "\n" + spotify : script;
        await page.executeJavaScriptInIsolatedWorld(42, [{code:adapter}]);
        await js(`document.body.insertAdjacentHTML("beforeend",
            '<section id="${id}" style="position:fixed;bottom:15px;left:15px">' +
            '<button hidden>Hidden</button><button id="reject">Reject</button>' +
            '<button disabled>Disabled</button><button id="accept">Accept</button>' +
            '<div role="button" id="prefs">Preferences</div></section>')`);
        page.focus();
        page.debugger.attach();
        await typeKeys("reject", "Enter", "ArrowLeft");
        assert(await js('document.activeElement.hasAttribute("data-visus-consent-focus")'));
        await typeKeys("accept", "ArrowRight");
        await typeKeys("reject", "ArrowLeft");
        assert.deepEqual(await js("window.actions"), []);
        await typeKeys("reject", "Enter");
        assert.deepEqual(await js("window.actions"), ["reject"]);
        await typeKeys("accept", "ArrowRight", "Enter");
        assert.deepEqual(await js("window.actions"), ["reject","accept"]);
        await typeKeys("prefs", "ArrowDown", "Enter");
        assert.deepEqual(await js("window.actions"), ["reject","accept","prefs"]);
        // A preferences panel can open while the original banner remains
        // visible. Never activate a background choice or a clipped button.
        await js(`document.body.insertAdjacentHTML("beforeend",
            '<section role="dialog" aria-modal="true" aria-label="Cookie preferences" ' +
            'style="position:fixed;top:20px;left:40px;height:90px;overflow:auto;width:260px">' +
            '<div style="height:140px"></div><input type="checkbox" id="optional"><div style="height:180px"></div>' +
            '<button id="save">Save preferences</button></section>')`);
        await typeKeys("optional", "Enter");
        assert.deepEqual(await js("window.actions"), ["reject","accept","prefs"]);
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {
            type:"keyDown", key:"Enter", code:"Enter", windowsVirtualKeyCode:13, autoRepeat:true, text:"\r"
        });
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {
            type:"keyUp", key:"Enter", code:"Enter", windowsVirtualKeyCode:13
        });
        await key("Enter", "optional");
        assert(!await js('document.querySelector("#optional").checked'));
        await typeKeys("optional", "Enter");
        assert(await js('document.querySelector("#optional").checked'));
        await typeKeys("save", "ArrowDown");
        await typeKeys("optional", "ArrowUp");
        await typeKeys("save", "ArrowDown", "Enter");
        assert.deepEqual(await js("window.actions"), ["reject","accept","prefs","optional","save"]);
        page.debugger.detach();
    }
    console.log("Offline consent: focus containment, explicit Reject, Accept and Preferences passed");
    await js(`document.body.innerHTML = '<button id="behind">Behind</button><div id="usercentrics-root"></div>';
        document.querySelector("#behind").focus();
        window.actions = [];
        window.panel = document.querySelector("#usercentrics-root").attachShadow({mode:"open"});
        panel.innerHTML = '<button id="no">Reject</button><button id="yes">Accept</button><button id="settings">Preferences</button>';
        true`);
    page.debugger.attach();
    for (const [direction, choice] of [["Enter","no"],["ArrowRight","yes"],
            ["ArrowRight","settings"],["ArrowLeft","yes"],["ArrowLeft","no"]]) {
        await typeKeys("usercentrics-root", direction);
        assert.equal(await js("panel.activeElement.id"), choice);
        assert(await js('panel.activeElement.hasAttribute("data-visus-consent-focus")'));
        assert.deepEqual(await js("window.actions"), []);
    }
    await typeKeys("usercentrics-root", "Enter", "ArrowRight", "Enter", "ArrowRight", "Enter");
    assert.deepEqual(await js("window.actions"), ["no","yes","settings"]);
    page.debugger.detach();
    console.log("Consent preferences, scrolling and open shadow controls passed");
    // Synthetic provider pages: one fully visible card, a clipped neighbour,
    // an unrelated row below and a dynamic details dialog.
    page.session.protocol.unhandle("https");
    const fixtures = {
        "www.netflix.com": '<select id="language"><option>Deutsch</option></select>',
        "www.primevideo.com": '<button id="rental" onclick="window.ordered=true">Rent</button>',
        "www.disneyplus.com": '<input id="pin" inputmode="numeric" maxlength="1">',
        "www.joyn.at": '<button disabled data-testid="LLA">Previous</button>'
    };
    page.session.protocol.handle("https", request => new Response(`
        <style>
          #lane {width:230px;display:flex;overflow-x:auto;gap:12px}
          #lane a {display:block;flex:0 0 200px;height:110px}
          #other {margin-left:210px}
        </style>
        <div id="lane">
          <a id="one" href="#1">One</a><a id="two" href="#2">Two</a>
          <a aria-disabled="true" href="#x">Unavailable</a><a id="three" href="#3">Three</a>
        </div>
        <button id="other">Another row</button>
        ${fixtures[new URL(request.url).hostname]}
        <div id="details" role="dialog" aria-modal="true" hidden>
          <button id="close">Close</button><button id="more">More</button>
        </div>`, {headers: {"Content-Type": "text/html"}}));
    for (const host of Object.keys(fixtures)) {
        await win.loadURL("https://" + host + (host === "www.disneyplus.com" ? "/en-at" : "/"));
        const providerScript = [consent, login, navigationScript].join("\n");
        await page.executeJavaScriptInIsolatedWorld(42, [{code: providerScript}]);
        await key("ArrowDown", "one");
        await key("ArrowRight", "two");
        assert(await js('document.querySelector("#lane").scrollLeft > 0'));
        await key("ArrowRight", "three");
        await key("ArrowRight", "three");
        // A wheel scroll can leave the keyboard focus outside the lane.
        await js(`window.opens = 0;
            document.querySelector("#three").onclick = e => { e.preventDefault(); window.opens++; };
            document.querySelector("#lane").scrollLeft = 0`);
        const hasRing = () => js('!!document.documentElement.querySelector(":scope > div[aria-hidden=true]")');
        await js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
        assert(!await hasRing(), "Clipped selection drew over unrelated content");
        page.focus();
        page.debugger.attach();
        await browserKey("Enter", 13, "three");
        assert.equal(await js("window.opens"), 0, "OK activated a clipped link on " + host);
        assert(await js("document.querySelector('#lane').scrollLeft > 0"), "OK must reveal the card");
        assert(await hasRing(), "The recovered card needs visible focus");
        assert(await js(`(() => {
            const repeat = new KeyboardEvent("keydown", {key:"Enter", repeat:true, bubbles:true, cancelable:true});
            document.activeElement.dispatchEvent(repeat);
            return repeat.defaultPrevented;
        })()`), "Held OK opened a recovered card");
        await browserKey("Enter", 13, "three");
        assert.equal(await js("window.opens"), 1);
        await js('document.querySelector("#details").hidden = false');
        await browserKey("Enter", 13, "three");
        assert.equal(await js("window.opens"), 1, "OK escaped a newly opened modal");
        // The provider did not move focus into the dialog. The first arrow
        // should enter it, regardless of the previous link's coordinates.
        await js(`document.querySelector("#details").insertAdjacentHTML("afterbegin",
            '<button disabled>Disabled</button><button hidden>Hidden</button>');
            document.querySelector("#close").onclick = () => window.opens++; true`);
        await browserKey("ArrowRight", 39, "close");
        assert.equal(await js("window.opens"), 1);
        page.debugger.detach();
        await js('document.querySelector("#details").hidden = true');
        await js('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))');
        assert.equal(await js("document.activeElement.id"), "three");
        await key("ArrowLeft", "two");
        await js('document.querySelector("#details").hidden = false; document.querySelector("#close").focus()');
        await key("ArrowRight", "more");
        await key("ArrowRight", "more", false);
        await js('document.querySelector("#details").remove()');
        await js('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))');
        assert.equal(await js("document.activeElement.id"), "two");
        // A provider-selected return destination takes precedence.
        await js(`document.body.insertAdjacentHTML("beforeend",
            '<div aria-modal="true" id="panel"><button id="leave">Cancel</button></div>');
            document.querySelector("#leave").focus();
            document.querySelector("#panel").remove();
            document.querySelector("#other").focus()`);
        await js('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))');
        assert.equal(await js("document.activeElement.id"), "other");
        await js('document.querySelector("#two").focus()');
        // Even a paused, full-size video with controls must retain seeking.
        await js(`document.body.insertAdjacentHTML("beforeend",
            '<video controls style="position:fixed;inset:0;width:90vw;height:70vh;pointer-events:none"></video>')`);
        await key("ArrowLeft", "two", false);
        await js('document.querySelector("video").remove()');
        if (host === "www.netflix.com") {
            await js('document.querySelector("#language").focus()');
            await key("ArrowDown", "language", false);
            await js(`document.body.innerHTML = '<div class="profiles-gate-container" style="display:flex;gap:12px">' +
                '<a class="profile-link" id="adult" href="/browse">One</a>' +
                '<button id="edit">Edit</button><a class="profile-link" id="kids" href="/browse">Two</a></div>' +
                '<button id="manage">Manage profiles</button>';
                document.querySelector("#adult").focus()`);
            await key("ArrowRight", "kids");
            await key("ArrowLeft", "adult");
            await key("ArrowDown", "manage");
            await js(`{
                const shelf = n => '<div class="slider" style="display:flex;width:400px;margin-bottom:20px">' +
                    '<span class="handle handlePrev" role="button" tabindex="0" id="prev'+n+'" style="width:40px">‹</span>' +
                    '<div style="overflow:hidden;width:320px"><div class="sliderContent" style="display:flex;transition:transform .15s">' +
                    [0,1,2,3].map(i => '<div class="title-card" style="flex:none;width:160px;height:96px">' +
                        '<a style="display:block;height:96px" href="/watch/'+n+i+'" id="film'+n+i+'">Title</a></div>').join("") +
                    '</div></div><span class="handle handleNext" role="button" tabindex="0" id="next'+n+'" style="width:40px">›</span></div>';
                document.body.innerHTML = shelf(1) + shelf(2);
                window.turns = 0;
                document.querySelectorAll(".handle").forEach(handle => handle.onclick = () => {
                    window.turns++;
                    handle.closest(".slider").querySelector(".sliderContent").style.transform =
                        handle.matches(".handleNext") ? "translateX(-320px)" : "none";
                });
                document.querySelector("#film10").focus();
            }`);
            page.focus();
            page.debugger.attach();
            await browserKey("ArrowRight", 39, "film11");
            await browserKey("ArrowRight", 39, "next1");
            assert.equal(await js("window.turns"), 0);
            await browserKey("Enter", 13, "film12");
            assert(await js(`(() => {
                const repeat = new KeyboardEvent("keydown", {key:"Enter", repeat:true, bubbles:true, cancelable:true});
                document.activeElement.dispatchEvent(repeat);
                return repeat.defaultPrevented;
            })()`), "Holding OK after paging must not start a film");
            await browserKey("ArrowRight", 39, "film13");
            await browserKey("ArrowDown", 40, "film21");
            await browserKey("ArrowUp", 38, "film13");
            await browserKey("ArrowLeft", 37, "film12");
            await browserKey("ArrowLeft", 37, "prev1");
            await browserKey("Enter", 13, "film11");
            assert.equal(await js("window.turns"), 2);
            await browserKey("ArrowRight", 39, "next1");
            await browserKey("Enter", 13, "next1");
            await js('document.querySelector("#film20").focus()');
            await js('new Promise(resolve => setTimeout(resolve, 350))');
            assert.equal(await js("document.activeElement.id"), "film20", "Respect a new provider focus");
            page.debugger.detach();
            console.log("Netflix profiles, explicit carousel paging and visible columns passed");
        } else if (host === "www.disneyplus.com") {
            await js('document.querySelector("#pin").focus()');
            await key("ArrowLeft", "pin", false);
            await key("ArrowRight", "pin", false);
            await js(`{
                const shelf = kind => '<div data-testid="slider-container" role="region" ' +
                    'style="width:320px;overflow-x:scroll;scroll-snap-type:x mandatory;scroll-behavior:smooth">' +
                    '<ul style="display:flex;padding:0;margin:0;list-style:none">' +
                    [0,1,2,3].map(i => '<li data-testid="collection-tile-'+i+'" style="flex:none;width:160px;scroll-snap-align:start">' +
                        '<a id="'+kind+i+'" style="display:block;height:90px" href="'+(i%2 ? "/en-at" : "")+'/browse/'+kind+'-'+i+'">Tile</a>' +
                        '<button>More</button></li>').join("") + '</ul></div>';
                document.body.innerHTML = shelf("page") + '<a href="/commerce/billing">Subscribe</a>' +
                    '<a href="/en-at/browse/page-other">Footer</a>' + shelf("entity");
                document.querySelector("#page0").focus();
                document.querySelector("#page2").onclick = e => {e.preventDefault(); window.hubOpened = true};
                true;
            }`);
            await key("ArrowRight", "page1");
            await key("ArrowRight", "page2");
            await key("ArrowRight", "page3");
            await key("ArrowLeft", "page2");
            await key("ArrowDown", "entity0");
            await key("ArrowRight", "entity1");
            await key("ArrowUp", "page3");
            await key("ArrowLeft", "page2");
            assert(!await js("!!window.hubOpened"));
            page.focus();
            page.debugger.attach();
            await browserKey("Enter", 13, "page2");
            assert(await js("!!window.hubOpened"));
            page.debugger.detach();
            console.log("Disney+ brand hubs, snapping rows, visible columns and explicit OK passed");
            await js(`history.pushState({}, "", "/en-at/search");
                document.body.innerHTML = '<input id="query" type="search" style="width:450px">' +
                    '<div style="display:flex;margin-top:30px">' +
                    [0,1,2].map(i => '<a id="hit'+i+'" href="/en-at/browse/entity-'+i+
                        '" style="width:150px;height:80px">Title</a>').join("") + '</div>';
                document.querySelector("#query").oninput = () => history.replaceState({}, "", "/search?q=test");
                document.querySelector("#query").focus()`);
            page.debugger.attach();
            await typeKeys("query", "Enter");
            assert(await searchBoard(), "Disney+ search keyboard missing");
            await typeKeys("query", "Enter", "ArrowRight", "Enter", "Escape");
            assert(!await searchBoard() && await js('document.activeElement.value === "qw"'));
            await js('document.querySelector("#query").setAttribute("aria-expanded", "true")');
            await key("ArrowDown", "query", false);
            await js('document.querySelector("#query").removeAttribute("aria-expanded")');
            await typeKeys("hit0", "ArrowDown");
            await typeKeys("hit1", "ArrowRight");
            await typeKeys("query", "ArrowUp");
            await typeKeys("query", "Enter");
            assert(await searchBoard());
            await js('history.pushState({}, "", "/en-at/account")');
            assert(!await searchBoard());
            await typeKeys("query", "Enter");
            assert(!await searchBoard() && !await board());
            await js(`history.pushState({}, "", "/search");
                document.querySelector("#query").inputMode = "numeric"`);
            await typeKeys("query", "Enter");
            assert(!await searchBoard());
            await js(`document.body.innerHTML = '<input id="search-input" type="text">';
                document.querySelector("input").focus()`);
            await typeKeys("search-input", "Enter");
            assert(await searchBoard());
            await js('document.querySelector("input").maxLength = 1');
            assert(!await searchBoard(), "A single-character PIN field must stay native");
            await js('document.querySelector("input").type = "password"; document.querySelector("input").removeAttribute("maxlength")');
            await typeKeys("search-input", "Enter");
            assert(!await searchBoard() && !await board());
            page.debugger.detach();
            console.log("Disney+ catalog search, live routing, first result, return and account exclusions passed");
        } else if (host === "www.primevideo.com") {
            await key("ArrowDown", "other");
            await key("ArrowRight", "rental");
            assert.equal(await js("!!window.ordered"), false);
            await js(`document.body.innerHTML = '<form action="/search" method="GET">' +
                '<input type="search" id="pv-search-nav" name="phrase" required>' +
                '<button type="reset">Clear</button></form><button id="buy">Rent</button>';
                window.searches = 0;
                document.querySelector("form").onsubmit = e => { e.preventDefault(); window.searches++; };
                document.querySelector("#buy").onclick = () => window.ordered = true;
                document.querySelector("#pv-search-nav").focus()`);
            page.focus();
            page.debugger.attach();
            const primeKeys = (...keys) => typeKeys("pv-search-nav", ...keys);
            await primeKeys("Enter");
            assert(await searchBoard(), "Prime catalog search should open with OK");
            await primeKeys("Enter", "Escape");
            assert(!await searchBoard() && await js('document.activeElement.value === "q" && !window.searches'));
            await primeKeys("Enter", "ArrowDown", "ArrowDown", "ArrowDown", ...Array(9).fill("ArrowRight"), "Enter");
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyDown", autoRepeat:true, text:"\r"});
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
            assert(!await searchBoard() && await js("window.searches === 1 && !window.ordered"));
            await primeKeys("Enter");
            assert(await searchBoard());
            await js('document.querySelector("form").action = "/checkout"');
            assert(!await searchBoard(), "Changed form must dismiss the keyboard");
            await js('document.querySelector("form").method = "post"; document.querySelector("form").action = "/search"');
            await primeKeys("Enter");
            assert(!await searchBoard() && !await board());
            await js(`history.pushState({}, "", "/login");
                document.querySelector("form").method = "get";
                document.querySelector("#pv-search-nav").focus()`);
            await primeKeys("Enter");
            assert(!await searchBoard(), "Search must not take over a login route");
            await js(`document.body.innerHTML = '<input type="password" id="password">';
                document.querySelector("input").focus()`);
            await typeKeys("password", "Enter");
            assert(!await searchBoard() && !await board());
            await js('history.pushState({}, "", "/")');
            page.debugger.detach();
            console.log("Prime search: editing, Back, explicit Search, form changes and login exclusion passed");
            // Prime's standard cards have a separate focus button over a
            // detail link. Super-carousel cards use a poster-link instead.
            await js(`{
                const shelf = (row, count) => '<section data-testid="navigation-carousel-wrapper" style="display:flex">' +
                    '<div data-testid="card-container-list" style="display:flex;width:320px;overflow-x:scroll">' +
                    Array.from({length:count}, (_,i) => '<article style="position:relative;flex:none;width:160px;height:110px" ' +
                        (row === 1 ? 'data-testid="card" data-card-entitlement="Unentitled"' : 'data-testid="super-carousel-card"') +
                        '><button style="position:absolute;inset:0" aria-expanded="false">Options</button>' +
                        '<a tabindex="-1" style="display:block;height:90px" id="prime'+row+i+'" ' +
                        (row === 1 ? '' : 'data-testid="poster-link" ') + 'href="/detail/'+row+i+'">Title</a>' +
                        '<button data-charge>Rent</button></article>').join("") + '</div>' +
                    '<button id="more'+row+'" data-testid="right-arrow" tabindex="-1" data-disabled="'+(row === 2)+'">Next</button></section>';
                document.body.innerHTML = shelf(1,4) + shelf(2,2);
                document.querySelectorAll("[data-charge]").forEach(b => b.onclick = () => window.ordered = true);
                document.querySelector("#more1").onclick = () => {
                    window.paged = true;
                    document.querySelector('[data-testid="card-container-list"]').scrollLeft = 0;
                };
                document.querySelector("#prime10").onclick = e => {e.preventDefault(); window.opened = true};
                document.querySelector("#prime10").focus();
            }`);
            await key("ArrowRight", "prime11");
            const outline = () => js('document.documentElement.querySelector(":scope > div[aria-hidden=true]").style.outlineColor');
            assert.equal(await outline(), "rgb(255, 195, 97)");
            await key("ArrowRight", "prime12");
            await key("ArrowRight", "prime13");
            await key("ArrowLeft", "prime12");
            await key("ArrowDown", "prime20");
            assert.equal(await outline(), "rgb(157, 228, 255)");
            await key("ArrowRight", "prime21");
            await key("ArrowRight", "prime21");
            await key("ArrowUp", "prime13");
            await key("ArrowRight", "more1");
            assert.equal(await js("!!window.paged || !!window.ordered"), false);
            await key("ArrowLeft", "prime13");
            page.focus();
            page.debugger.attach();
            await browserKey("ArrowRight", 39, "more1");
            await browserKey("Enter", 13, "prime10");
            assert(await js("!!window.paged && !window.opened"));
            await browserKey("Enter", 13, "prime10");
            assert(await js("!!window.opened"));
            page.debugger.detach();
            assert.equal(await js("!!window.ordered"), false);
            console.log("Prime Video overlay cards, access cue, visible columns and row arrows passed");

            // The focused card can gain or lose its access marker in place.
            // Blue means no explicit warning, not that the title is included.
            await js(`{
                document.body.innerHTML = '<section id="cueRow" style="display:flex;gap:40px;margin:50px">' +
                    '<a id="cueFirst" style="width:180px;height:110px" href="/detail/first">First</a>' +
                    '<article id="cueTile" data-testid="card"><a id="cueLink" style="display:block;width:180px;height:110px" ' +
                    'href="/detail/lantern">Lantern</a></article></section>';
                window.cueVisits = [];
                window.cueBack = 0;
                document.querySelector("#cueRow").onclick = e => {
                    e.preventDefault();
                    cueVisits.push(e.target.pathname);
                    const shelf = document.body.innerHTML;
                    history.pushState({}, "", e.target.pathname);
                    document.body.innerHTML = "<p>Details</p>";
                    window.addEventListener("popstate", () => {
                        cueBack++;
                        document.body.innerHTML = shelf;
                    }, {once:true});
                };
                document.querySelector("#cueFirst").focus();
            }`);
            await key("ArrowRight", "cueLink");
            const blue = "rgb(157, 228, 255)", amber = "rgb(255, 195, 97)";
            async function cue(color, id = "cueLink") {
                await js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
                assert.equal(await js("document.activeElement.id"), id);
                assert.equal(await outline(), color);
            }
            await cue(blue);
            await js(`{
                window.cueAnchor = document.activeElement;
                window.cueMotion = 0;
                window.movedCue = () => cueMotion++;
                for (const type of ["scroll", "resize", "focusin", "focusout"])
                    window.addEventListener(type, movedCue, true);
            }`);
            await js('document.querySelector("#cueTile").dataset.cardEntitlement = "Unentitled"');
            await cue(amber);
            await js('document.querySelector("#cueTile").removeAttribute("data-card-entitlement")');
            await cue(blue);
            assert(await js(`(() => {
                for (const type of ["scroll", "resize", "focusin", "focusout"])
                    window.removeEventListener(type, movedCue, true);
                return cueMotion === 0 && document.activeElement === cueAnchor &&
                    cueAnchor.pathname === "/detail/lantern";
            })()`));
            // Observing attributes must not replace the child-list watch
            // on this same tile. Restore only the matching detail link.
            await js("cueAnchor.replaceWith(cueAnchor.cloneNode(true))");
            await cue(blue);
            assert(await js("document.activeElement !== cueAnchor"));
            await js('document.querySelector("#cueTile").dataset.cardEntitlement = "unentitled"');
            await cue(blue);
            await key("ArrowLeft", "cueFirst");
            await js('document.querySelector("#cueTile").dataset.cardEntitlement = "Unentitled"');
            await cue(blue, "cueFirst");
            // A plain detail link is itself the tile.
            await js('document.activeElement.dataset.cardEntitlement = "Unentitled"');
            await cue(amber, "cueFirst");
            await key("ArrowRight", "cueLink");
            await cue(amber);
            await js('document.querySelector("#cueTile").removeAttribute("data-card-entitlement")');
            await cue(blue);
            assert.deepEqual(await js("cueVisits"), []);
            page.focus();
            page.debugger.attach();
            await browserKey("Enter", 13, "");
            assert.deepEqual(await js("cueVisits"), ["/detail/lantern"]);
            await browserKey("Escape", 27, "cueLink");
            await cue(blue);
            assert.deepEqual(await js("[cueVisits, cueBack]"), [["/detail/lantern"], 1]);
            // Redrawing a cue must not accept a recycled destination.
            await js(`document.activeElement.onclick = e => { e.preventDefault(); cueVisits.push(e.target.pathname); };
                document.activeElement.href = "/detail/reused";
                document.querySelector("#cueTile").dataset.cardEntitlement = "Unentitled"`);
            await cue(amber);
            await browserKey("Enter", 13, "cueLink");
            assert.deepEqual(await js("cueVisits"), ["/detail/lantern"]);
            page.debugger.detach();
            console.log("Prime in-place access cue, same-card link replacement and deliberate details/Back passed");
        } else {
            await js('document.querySelector("#lane").insertAdjacentHTML("beforeend", \'<a id="live" href="#live">Live</a>\')');
            await key("ArrowRight", "three");
            await key("ArrowRight", "live");
            await js(`document.body.insertAdjacentHTML("beforeend",
                '<button id="nextLane" data-testid="LRA" style="position:absolute;top:24px;left:260px" onclick="window.advanced=true">More titles</button>')`);
            await key("ArrowRight", "nextLane");
            assert.equal(await js("!!window.advanced"), false);
            await js(`{
                const lane = (id, links) => '<section data-testid="'+id+'" style="display:flex">' +
                    '<div style="width:320px;overflow-x:scroll;display:flex">' +
                    links.map((href,i) => '<div style="flex:none;width:160px">' +
                        '<a style="display:block;height:84px" id="'+id+i+'" data-testid="'+(id==="LL"?"LLP":"CSP")+
                        '" href="'+href+'">Programme</a><button>Options</button></div>').join("") +
                    '</div><button data-testid="LRA" id="more'+id+'">Next</button></section>';
                document.body.innerHTML = '<nav><a href="/play/live-tv">Live TV</a></nav>' +
                    lane("LL",[1,2,3,4].map(n=>"/play/live-tv?channel_id="+n+"&from=%2F")) +
                    '<a href="/serien/genre/drama">Genre menu</a>' +
                    lane("LS",["/serien/one","/filme/two","/serien/three"]);
                document.querySelector("#moreLL").onclick = e => {
                    window.advanced = true;
                    e.target.previousElementSibling.scrollLeft = 0;
                };
                document.querySelector("#LL0").onclick = e => {e.preventDefault(); window.channelSelected = true};
                document.querySelector("#LL0").focus();
            }`);
            await key("ArrowRight", "LL1");
            await key("ArrowRight", "LL2");
            await key("ArrowRight", "LL3");
            await key("ArrowLeft", "LL2");
            await key("ArrowDown", "LS0");
            await key("ArrowRight", "LS1");
            await key("ArrowUp", "LL3");
            await key("ArrowRight", "moreLL");
            assert(!await js("!!window.advanced || !!window.channelSelected"));
            page.focus();
            page.debugger.attach();
            await browserKey("Enter", 13, "LL0");
            assert(await js("!!window.advanced && !window.channelSelected"));
            await browserKey("Enter", 13, "LL0");
            assert(await js("!!window.channelSelected"));
            page.debugger.detach();
            console.log("Joyn live channel links, film/series rows, paging and explicit OK passed");
            // The real search link is zero-sized, with a positioned child covering the card.
            await js(`history.pushState({}, "", "/suche");
                document.body.innerHTML = '<div data-testid="SRCHPM">' +
                    '<input id="query" type="search" data-testid="SRCHINP" style="width:430px">' +
                    '<button id="clear">Clear</button><button data-testid="LRA">Next</button>' +
                    '<div style="display:flex;overflow-x:scroll;width:450px;margin-top:60px">' +
                    [0,1,2,3].map(i => '<div data-testid="CS" style="position:relative;flex:none;width:150px;height:200px">' +
                        '<a id="joy'+i+'" data-testid="SRCHCRESSTD-Series" style="display:block;width:0;height:0" href="/serien/'+i+'">' +
                        '<span style="position:absolute;inset:0">Series</span></a></div>').join("") + '</div></div>';
                document.querySelector("[data-testid=SRCHPM]").onclick = e => { e.preventDefault(); window.chosen = true; };
                document.querySelector("#query").focus()`);
            page.debugger.attach();
            await typeKeys("query", "Enter");
            assert(await searchBoard(), "Joyn search keyboard missing");
            await typeKeys("query", "Enter", "ArrowRight", "Enter", "Escape");
            assert(!await searchBoard() && await js('document.activeElement.value === "qw"'));
            await typeKeys("joy0", "ArrowDown");
            assert.equal(await js('document.documentElement.querySelector(":scope > div[aria-hidden=true]").style.width'), "150px");
            await browserKey("Enter", 13, "joy0");
            assert(await js("window.chosen"), "OK must compare the card, not the zero-sized anchor");
            await js("window.chosen = false");
            for (const id of ["joy1","joy2","joy3"]) await typeKeys(id, "ArrowRight");
            await typeKeys("query", "ArrowUp");
            await js('document.querySelectorAll("[data-testid=CS]").forEach((el,i) => {if(i) el.remove()})');
            // After scrolling, Joyn's sticky header covers the poster's
            // upper edge, but the center is still below the query.
            await js('document.querySelector("[data-testid=CS]").parentElement.style.marginTop = "-8px"');
            await typeKeys("joy0", "ArrowDown");
            await typeKeys("query", "ArrowUp");
            assert(!await js("!!window.chosen"));
            await typeKeys("query", "Enter");
            assert(await searchBoard());
            await js(`const cmp = document.createElement("cmp-banner");
                document.body.append(cmp);
                cmp.attachShadow({mode:"open"}).innerHTML = '<button>Preferences</button>';
                cmp.shadowRoot.querySelector("button").focus()`);
            assert(!await searchBoard());
            await key("ArrowUp", "", false);
            await js('document.querySelector("cmp-banner").remove(); document.querySelector("#query").focus()');
            await typeKeys("query", "Enter");
            assert(await searchBoard());
            await js('history.pushState({}, "", "/login")');
            assert(!await searchBoard());
            await typeKeys("query", "Enter");
            assert(!await searchBoard() && !await board());
            await js('history.pushState({}, "", "/")');
            page.debugger.detach();
            console.log("Joyn search keyboard, full card focus, scrolling and query return passed");
        }
        page.focus();
        page.debugger.attach();
        // Replace the live search field during a selected-text edit. The
        // new input has the same selector, but is not the previous draft.
        const fieldId = host === "www.primevideo.com" ? "pv-search-nav" : "query";
        const originalPath = await js("location.pathname");
        const fieldName = host === "www.netflix.com" ? "searchInput" : "phrase";
        const route = host === "www.joyn.at" ? "/suche" : "/search";
        await js(`{
            history.replaceState({}, "", "${route}");
            document.body.innerHTML = '<form class="searchInput" data-testid="SRCHPM" action="/search" method="get">' +
                '<input type="search" id="${fieldId}" name="${fieldName}" data-testid="SRCHINP">' +
                '<br><button id="submit" type="submit">Search</button></form>';
            window.submissions = 0;
            document.querySelector("form").onsubmit = e => { e.preventDefault(); window.submissions++; };
            const input = document.querySelector("input");
            input.focus();
            input.value = "Blue Moon";
            input.setSelectionRange(0,4);
        }`);
        await js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
        await typeKeys(fieldId, "Enter");
        assert(await searchBoard());
        await typeKeys(fieldId, "Enter", "Escape");
        assert(!await searchBoard() && await js('document.activeElement.value === "q Moon" && !window.submissions'));
        await js('document.activeElement.setSelectionRange(2,6)');
        await typeKeys(fieldId, "Enter", "ArrowDown", "ArrowDown", "ArrowDown",
            ...Array(8).fill("ArrowRight"), "Enter", "Escape");
        assert(!await searchBoard() && await js('document.activeElement.value === "q " && !window.submissions'));
        // Chromium clears a focused type=search on Escape. Only repeats
        // of the press that dismissed this field's keyboard belong to us.
        const backKey = (type, autoRepeat = false) => page.debugger.sendCommand("Input.dispatchKeyEvent",
            {key:"Escape", code:"Escape", windowsVirtualKeyCode:27, type, autoRepeat});
        await js(`{
            const form = document.querySelector("form");
            form.onkeydown = e => { if (e.key === "Escape") window.backs.push(e.repeat); };
            form.onkeyup = e => { if (e.key === "Escape") window.releases++; };
            form.oninput = () => window.changes++;
            true;
        }`);
        for (const mode of ["held", "released", "fresh", "button", "restored", "replacement", "readonly", "route"]) {
            await js(`{
                const input = document.querySelector("input");
                input.focus();
                input.value = "";
                window.backs = [];
                window.releases = 0;
                window.changes = 0;
            }`);
            await typeKeys(fieldId, "Enter", "Enter", "ArrowRight", "Enter");
            assert(await searchBoard());
            await backKey("keyDown");
            assert(!await searchBoard());
            assert(await js('document.activeElement.value === "qw" && changes === 2 && !backs.length'));
            if (mode === "released") await backKey("keyUp");
            if (mode === "button" || mode === "restored") await js('document.querySelector("#submit").focus()');
            if (mode === "restored") await js('document.querySelector("input").focus()');
            if (mode === "replacement") await js(`{
                const input = document.querySelector("input"), next = input.cloneNode();
                input.replaceWith(next); next.value = "qw"; next.focus();
            }`);
            if (mode === "readonly") {
                await js('document.activeElement.readOnly = true');
                await js('document.activeElement.readOnly = false');
            }
            if (mode === "route") {
                await js('history.replaceState({}, "", "/other")');
                await js(`history.replaceState({}, "", "${route}")`);
            }
            if (mode === "held") {
                await backKey("keyDown", true);
                await backKey("keyDown", true);
                await backKey("keyUp");
                assert.deepEqual(await js('[document.activeElement.value, backs, releases, changes]'),
                    ["qw", [], 1, 2], host + " held Back edited the search");
            }
            // A fresh press (even without a previous keyup), or a repeat
            // after losing the field, must still reach the native control.
            const repeat = mode !== "held" && mode !== "fresh";
            await backKey("keyDown", repeat);
            await backKey("keyUp");
            const button = mode === "button";
            assert.deepEqual(await js(`[document.activeElement.id, document.querySelector("input").value,
                backs, releases, changes, location.pathname, submissions]`),
                [button ? "submit" : fieldId, button ? "qw" : "", [repeat],
                 mode === "held" || mode === "released" ? 2 : 1, button ? 2 : 3, route, 0], host + " " + mode);
        }
        await typeKeys(fieldId, "Enter", "Enter", "Escape");
        const letter = {key:"x", code:"KeyX", windowsVirtualKeyCode:88};
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {...letter, type:"keyDown", text:"x"});
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {...letter, type:"keyUp"});
        assert(!await searchBoard() && await js('document.activeElement.value === "qx" && !submissions'));
        console.log(host, "search Back repeats, fresh Escape and field handoff passed");
        for (const focus of ["body", "replacement", "submit"]) {
            await js(`{
                const input = document.querySelector("input");
                input.focus();
                input.value = "Blue Moon";
                input.setSelectionRange(0,4);
                window.edited = false;
                input.oninput = () => {
                    window.edited = input.value === "w Moon";
                    const next = input.cloneNode(false);
                    next.value = "New";
                    input.replaceWith(next);
                    if ("${focus}" === "replacement") next.focus();
                    if ("${focus}" === "submit") document.querySelector("#submit").focus();
                };
                true;
            }`);
            await typeKeys(fieldId, "Enter", "ArrowRight");
            assert(await searchBoard());
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyDown", text:"\r"});
            await js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
            assert(!await searchBoard());
            assert.equal(await js("document.activeElement.id"), focus === "body" ? "" : focus === "submit" ? "submit" : fieldId);
            assert(await js('window.edited && document.querySelector("input").value === "New" && !window.submissions'));
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyDown", autoRepeat:true, text:"\r"});
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
            assert(!await searchBoard() && await js('document.querySelector("input").value === "New"'));
            assert.equal(await js("window.submissions"), 0, "Held editing OK submitted after focus moved to " + focus);
            if (focus === "body") await typeKeys(fieldId, "ArrowDown");
            if (focus === "submit") {
                await typeKeys("submit", "Enter");
                assert.equal(await js("window.submissions"), 1, "Fresh search must still submit once");
                await js("window.submissions = 0");
                await typeKeys(fieldId, "ArrowUp");
            }
            await typeKeys(fieldId, "Enter", "Enter", "Escape");
            assert(!await searchBoard() && await js('document.activeElement.value === "Newq" && !window.submissions'));
        }
        await js(`history.replaceState({}, "", ${JSON.stringify(originalPath)})`);
        console.log(host, "selected text, replacement, focus and explicit search passed");
        page.debugger.detach();
        // A non-scrolling grid must not jump to the next row at its edge.
        await js(`document.body.innerHTML = '<button id="edge">First</button>' +
            '<div style="margin-left:120px"><button id="below">Second</button></div>';
            document.querySelector("#edge").focus()`);
        await key("ArrowRight", "edge", false);
        await key("ArrowDown", "below");
        await key("ArrowUp", "edge");
        const prefix = {"www.netflix.com": "/watch/", "www.primevideo.com": "/detail/",
            "www.disneyplus.com": "/browse/entity-", "www.joyn.at": "/play/filme/"}[host];
        await js(`document.body.innerHTML = '<div data-testid="card"><a id="movie" href="${prefix}1">Film</a>' +
            '<button>Options</button><a href="${prefix}1">Duplicate</a></div>' +
            '<button>Account</button><a id="show" href="${prefix}2">Show</a><button>Share</button>';
            document.querySelector("div").style.display = "inline";
            document.querySelector("#movie").focus()`);
        await key("ArrowRight", "show");
        await key("ArrowRight", "show");
        await key("ArrowLeft", "movie");
        // A shelf changes without a scroll, resize or navigation event.
        // OK on a recycled link must not follow the new URL by surprise.
        await js(`{
            const row = ids => '<section style="display:flex;gap:12px">' +
                ids.map(id => '<a id="film'+id+'" style="width:160px;height:85px" href="${prefix}'+id+'">Film '+id+'</a>').join("") + '</section>';
            document.body.innerHTML = '<main id="shelves">' + row([1,2,3]) + row([4,5,6]) + '</main>';
            window.rebuild = ids => document.querySelector("#shelves section:last-child").outerHTML = row(ids);
            window.insertRow = ids => document.querySelector("#shelves").insertAdjacentHTML("afterbegin", row(ids));
            window.visits = [];
            document.querySelector("#shelves").onclick = e => {
                e.preventDefault();
                window.visits.push(e.target.pathname);
                const home = document.body.innerHTML;
                history.pushState({}, "", "/details");
                document.body.innerHTML = '<button id="info">Details</button>';
                window.addEventListener("popstate", () => document.body.innerHTML = home, {once:true});
            };
            document.querySelector("#film1").focus();
        }`);
        page.focus();
        page.debugger.attach();
        await browserKey("ArrowRight", 39, "film2");
        await browserKey("ArrowDown", 40, "film5");
        const paintShelf = () => js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
        const rendered = async id => {
            await paintShelf();
            return js(`(() => {
                const link = document.activeElement;
                const ring = document.documentElement.querySelector(":scope > div[aria-hidden=true]");
                if (!ring || link.id !== "${id}") return false;
                const a = link.getBoundingClientRect(), b = ring.getBoundingClientRect();
                return a.left === b.left && a.top === b.top && a.width === b.width && a.height === b.height &&
                    link.contains(document.elementFromPoint(a.left + a.width / 2, a.top + a.height / 2));
            })()`);
        };
        assert(await rendered("film5"));
        await js("window.insertRow([7,8])");
        assert(await rendered("film5"), "Ring stayed on the wrong shelf after insertion");
        await js("window.rebuild([5,6,4])");
        assert(await rendered("film5"), "Focus lost on reordered shelf");
        await browserKey("ArrowRight", 39, "film6");
        await js(`document.querySelector("#film6").href = "${prefix}9";
                  document.querySelector("#film6").textContent = "Film 9"`);
        await browserKey("Enter", 13, "film6");
        assert.deepEqual(await js("window.visits"), [], "Recycled poster opened without fresh intent");
        assert(await rendered("film6"));
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyDown", autoRepeat:true, text:"\r"});
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
        assert.deepEqual(await js("window.visits"), [], "Held OK opened a replacement");
        await browserKey("Enter", 13, "");
        assert.deepEqual(await js("window.visits"), [prefix + "9"]);
        await browserKey("Escape", 27, "film6");
        assert(await rendered("film6"));
        assert.equal(await js("document.activeElement.pathname"), prefix + "9");
        await js("window.rebuild([10,11,12])");
        assert(await rendered("film11"), "Replacement lost the selected column");
        await browserKey("Enter", 13, "film11");
        assert.deepEqual(await js("window.visits"), [prefix + "9"]);
        await js(`document.querySelector("#shelves").style.cssText = "height:265px;overflow:auto;overflow-anchor:none";
            window.insertRow([13,14])`);
        assert(await rendered("film11"), "Insertion pushed the selection out of the scrollport");
        await js(`window.rebuild([15,16,17]); document.querySelector("#film2").focus()`);
        await paintShelf();
        assert.equal(await js("document.activeElement.id"), "film2", "Explicit focus was stolen");
        await browserKey("ArrowRight", 39, "film3");
        assert(await rendered("film3"));
        await js(`history.pushState({}, "", "/other");
            document.querySelector("#film3").parentElement.outerHTML =
                '<section><a href="${prefix}3" id="related">Related</a></section>'`);
        await paintShelf();
        assert(await js("document.activeElement === document.body"), "Shelf recovery crossed a route change");
        // Keep a real Enter key down across separate paints. A provider may
        // put focus on a new card even though the viewer never moved there.
        const pressOK = autoRepeat => page.debugger.sendCommand("Input.dispatchKeyEvent",
            {...ok, type:"keyDown", autoRepeat, text:"\r"});
        // An existing spacer can move every card without replacing a node
        // or firing a scroll/resize event. The fixed ring still covers row 1.
        for (const wrapped of [false, true]) {
            await js(`{
                const row = n => '<section style="display:flex;gap:24px;height:112px">' +
                    [n,n+1,n+2].map(i => {
                        const link = '<a id="film'+i+'" href="${prefix}'+i+'" ' +
                            'style="display:block;width:160px;height:72px">Film '+i+'</a>';
                        return ${wrapped} ? '<div data-testid="card" style="padding:8px;width:164px;height:72px">'+link+'</div>' : link;
                    }).join("") + '</section>';
                document.body.innerHTML = '<main style="padding:20px;transform:translate(.37px,.23px)">' +
                    '<div id="gap" style="height:16px"></div>' + row(1)+row(4)+row(7) + '</main>';
                const main = document.querySelector("main");
                const link = main.querySelector("#film5");
                window.visits = [];
                main.onclick = e => {
                    e.preventDefault();
                    window.visits.push([e.target.id, e.target.pathname, e.isTrusted]);
                };
                window.placement = () => {
                    const ring = document.documentElement.querySelector(":scope > div[aria-hidden=true]");
                    const r = ring?.getBoundingClientRect();
                    const tile = ${wrapped} ? link.parentElement : link;
                    const t = tile.getBoundingClientRect();
                    const center = box => document.elementFromPoint(box.x + box.width/2, box.y + box.height/2)?.id;
                    return [document.activeElement === link, center(t), r ? center(r) : null,
                        !!r && ["left","top","right","bottom"].every(k => Math.abs(r[k]-t[k]) < .5)];
                };
                main.querySelector("#film1").focus();
            }`);
            await paintShelf();
            await browserKey("ArrowRight", 39, "film2");
            await browserKey("ArrowDown", 40, "film5");
            const aligned = [true, "film5", "film5", true];
            const click = ["film5", prefix + "5", true];
            await paintShelf();
            assert.deepEqual(await js("placement()"), aligned);
            await browserKey("Enter", 13, "film5");
            assert.deepEqual(await js("window.visits"), [click]);
            for (const missing of [false, true]) {
                await js(missing
                    ? 'document.documentElement.querySelector(":scope > div[aria-hidden=true]").remove()'
                    : 'document.querySelector("#gap").style.height = "128px"');
                await paintShelf();
                assert.deepEqual(await js("placement()"), [true, "film5", missing ? null : "film2", false]);
                await js("window.visits = []; true");
                await pressOK(false);
                await paintShelf();
                assert.deepEqual(await js("window.visits"), [], "OK followed a misaligned poster on " + host);
                assert.deepEqual(await js("placement()"), aligned);
                await pressOK(true);
                await pressOK(true);
                await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
                assert.deepEqual(await js("window.visits"), [], "Held OK opened a realigned poster");
                await browserKey("Enter", 13, "film5");
                assert.deepEqual(await js("window.visits"), [click]);
            }
            // Pointer handoff clears Visus selection, not native activation.
            await js('document.activeElement.dispatchEvent(new PointerEvent("pointerdown", {bubbles:true}))');
            assert(!await hasRing());
            await browserKey("Enter", 13, "film5");
            assert.deepEqual(await js("window.visits"), [click, click]);
        }
        console.log(host, "layout shift, missing ring, wrapped cards, repeats and pointer handoff passed");
        for (const redirect of ["", "duplicate", "other", "retry"]) {
            await js(`{
                const card = (id, number) => '<a id="'+id+'" style="display:inline-block;width:160px;height:85px" ' +
                    'href="${prefix}'+number+'">'+id+'</a>';
                document.body.innerHTML = '<main id="slow"><section>' +
                    card("first", 21) + card("original", 22) + '</section></main>';
                window.visits = [];
                const main = document.querySelector("#slow");
                window.delivered = [];
                main.onkeydown = e => {
                    if (e.key === "Enter") window.delivered.push([e.target.id, e.repeat]);
                };
                main.onclick = event => {
                    event.preventDefault();
                    window.visits.push(event.target.id);
                    if (event.target.id === "original") {
                        main.innerHTML = "<p>Loading</p><button id=retry>Retry</button>";
                        if ("${redirect}" === "retry") main.querySelector("button").focus();
                    }
                };
                window.completeRow = () => {
                    main.innerHTML = '<section>' + card("duplicate", 22) + card("other", 23) +
                        card("last", 22) + '</section>';
                    const id = "${redirect}";
                    if (id && id !== "retry") document.getElementById(id).focus();
                };
                document.querySelector("#first").focus();
            }`);
            await browserKey("ArrowRight", 39, "original");
            assert(await rendered("original"));
            await pressOK(false);
            await paintShelf();
            assert.equal(await js("document.activeElement.id"), redirect === "retry" ? "retry" : "");
            assert(!await hasRing());
            await pressOK(true);
            assert.deepEqual(await js("window.visits"), ["original"], "Held OK activated Retry");
            await js("window.completeRow()");
            await paintShelf();
            assert.equal(await js("document.activeElement.id"), redirect === "retry" ? "" : redirect);
            assert(!await hasRing(), "Gap guessed a duplicate destination");
            await pressOK(true);
            await pressOK(true);
            await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
            assert.deepEqual(await js("window.visits"), ["original"], "Held OK opened a replacement: " + redirect);
            assert.deepEqual(await js("window.delivered"), [["original", false]], "Repeats reached the new row");
            const next = redirect === "other" ? "last" : redirect === "duplicate" ? "other" : "duplicate";
            await browserKey("ArrowRight", 39, next);
            assert(await rendered(next));
            await browserKey("Enter", 13, next);
            assert.deepEqual(await js("window.visits"), ["original", next]);
        }
        console.log(host, "held OK across loading, duplicate destinations and fresh selection passed");
        // Unlike the background-focus case, a native dialog moves focus
        // to its autofocus button before the viewer has released poster OK.
        await js(`{
            document.body.innerHTML = '<a id="start" href="${prefix}31">First</a> ' +
                '<a id="poster" href="${prefix}32">Second</a>' +
                '<dialog aria-label="Film details"><button type="button" id="summary" autofocus>Summary</button></dialog>';
            const details = document.querySelector("dialog");
            window.visits = [];
            document.querySelector("#poster").onclick = e => {
                e.preventDefault();
                window.visits.push("poster");
                details.showModal();
            };
            document.querySelector("#summary").onclick = () => window.visits.push("summary");
            document.querySelector("#start").focus();
        }`);
        await browserKey("ArrowRight", 39, "poster");
        assert(await rendered("poster"));
        await pressOK(false);
        await paintShelf();
        assert.equal(await js("document.activeElement.id"), "summary");
        assert.deepEqual(await js("window.visits"), ["poster"]);
        await pressOK(true);
        await pressOK(true);
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
        assert.deepEqual(await js("window.visits"), ["poster"], "Held poster OK activated the dialog button");
        await browserKey("Enter", 13, "summary");
        assert.deepEqual(await js("window.visits"), ["poster", "summary"]);
        // Even a repeat belongs to the site if the press began here.
        await pressOK(false);
        await pressOK(true);
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
        assert.deepEqual(await js("window.visits"), ["poster", "summary", "summary", "summary"]);
        await browserKey("Escape", 27, "poster");
        assert(await js("!document.querySelector('dialog').open"));
        console.log(host, "poster OK, native dialog autofocus, fresh activation and Escape passed");
        // Chromium can autofocus the next form before its entrance animation
        // exposes any hit-testable choices. One OK must not make two decisions.
        for (const opener of ["poster", "prefs"]) {
            for (const transition of ["", "fade", "slide"]) {
                const choice = opener === "poster" ? "accept" : "reject";
                await js(`{
                    document.body.innerHTML = (${opener === "poster"} ?
                        '<a id="start" href="${prefix}31">First</a> <a id="poster" href="${prefix}32">Second</a>' :
                        '<section id="cookie-banner"><button id="prefs">Preferences</button></section>') +
                        '<dialog id="cookie-consent"><form><input type="submit" id="reject" value="Reject">' +
                        '<button id="accept">Accept</button></form></dialog>';
                    const panel = document.querySelector("dialog");
                    const form = panel.querySelector("form");
                    window.visits = [];
                    form.onsubmit = e => { e.preventDefault(); window.visits.push(e.submitter.id); };
                    document.getElementById("${choice}").autofocus = true;
                    document.getElementById("${opener}").onclick = e => {
                        e.preventDefault();
                        window.visits.push("${opener}");
                        if ("${opener}" === "prefs") e.target.hidden = true;
                        if ("${transition}" === "fade") form.style.opacity = "0";
                        if ("${transition}" === "slide") panel.style.transform = "translateX(110vw)";
                        panel.showModal();
                    };
                    document.querySelector("#start, #prefs").focus();
                }`);
                if (opener === "poster") {
                    await paintShelf();
                    await browserKey("ArrowRight", 39, "poster");
                    assert(await rendered("poster"));
                }
                await pressOK(false);
                await paintShelf();
                assert.equal(await js("document.activeElement.id"), choice);
                if (transition === "slide")
                    assert(await js("document.activeElement.getBoundingClientRect().left > innerWidth"));
                if (transition === "fade")
                    assert(!await js("document.activeElement.checkVisibility({opacityProperty:true})"));
                assert.deepEqual(await js("window.visits"), [opener]);
                await pressOK(true);
                assert.deepEqual(await js("window.visits"), [opener], "Held " + opener + " OK chose " + choice);
                if (transition) {
                    await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
                    await pressOK(false);
                    assert.deepEqual(await js("window.visits"), [opener], "Fresh OK chose invisible " + choice);
                    await js(`document.querySelector("dialog").style.transform = "";
                        document.querySelector("form").style.opacity = "1";`);
                }
                await paintShelf();
                await pressOK(true);
                await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
                assert.deepEqual(await js("window.visits"), [opener], "Making a choice visible spent an earlier OK");
                if (!transition) {
                    await browserKey("ArrowLeft", 37, "reject");
                    await browserKey("ArrowRight", 39, "accept");
                    if (choice === "reject") await browserKey("ArrowLeft", 37, "reject");
                }
                assert(await js(`(() => {
                    const el = document.activeElement, r = el.getBoundingClientRect();
                    return el.id === "${choice}" && el.checkVisibility({opacityProperty:true}) &&
                        document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === el;
                })()`));
                await browserKey("Enter", 13, choice);
                assert.deepEqual(await js("window.visits"), [opener, choice]);
                await js('document.querySelector("dialog").close()');
            }
        }
        // An unrelated form still owns native Enter, even on repeat.
        await js(`{
            document.body.innerHTML = '<form><button id="native">Details</button></form>';
            window.submissions = 0;
            document.querySelector("form").onsubmit = e => { e.preventDefault(); window.submissions++; };
            document.querySelector("#native").focus();
        }`);
        await pressOK(false);
        await pressOK(true);
        await page.debugger.sendCommand("Input.dispatchKeyEvent", {...ok, type:"keyUp"});
        assert.equal(await js("window.submissions"), 2);
        console.log(host, "consent autofocus, fade, slide-in, deliberate choices and native form passed");
        // The middle of a poster can be clickable while its title and
        // the top of the focus ring are under the sticky catalog header.
        await js(`{
            const row = ids => '<section style="display:flex;gap:16px;overflow:auto;margin-top:12px">' +
                ids.map(id => '<a id="rail'+id+'" style="flex:none;width:160px;height:140px" href="${prefix}'+id+'">Film '+id+'</a>').join("") + '</section>';
            const home = '<main style="width:400px;height:264px;overflow:auto;scrollbar-width:none">' +
                '<header style="position:sticky;top:0;height:86px;background:white;z-index:1">Browse</header>' +
                row([1,2,3]) + row([4,5]) + row([6,7,8]) + '</main>';
            window.visits = [];
            document.body.innerHTML = home;
            document.querySelector("main").onclick = e => {
                e.preventDefault();
                window.visits.push(e.target.id);
                history.pushState({}, "", "/details");
                document.body.innerHTML = '<button id="info">Details</button>';
                window.addEventListener("popstate", () => document.body.innerHTML = home, {once:true});
            };
            document.querySelector("#rail2").focus();
        }`);
        await paintShelf();
        assert(await js(`(() => {
            const edge = document.querySelector("section").getBoundingClientRect().right;
            const r = document.querySelector("#rail3").getBoundingClientRect();
            return r.left < edge && r.right > edge;
        })()`));
        const visiblePoster = async id => {
            assert(await rendered(id), host + " missing focus on " + id);
            assert(await js(`(() => {
                const link = document.activeElement, r = link.getBoundingClientRect();
                const panel = document.querySelector("main").getBoundingClientRect();
                const header = document.querySelector("header").getBoundingClientRect();
                return r.top >= header.bottom && r.bottom <= panel.bottom &&
                    r.left >= panel.left && r.right <= panel.right &&
                    link.contains(document.elementFromPoint(r.left + r.width / 2, r.top + 1));
            })()`), host + " clipped " + id);
        };
        await browserKey("ArrowRight", 39, "rail3");
        await visiblePoster("rail3");
        await browserKey("ArrowDown", 40, "rail5");
        await visiblePoster("rail5");
        assert.deepEqual(await js("window.visits"), []);
        await browserKey("Enter", 13, "");
        await browserKey("Escape", 27, "rail5");
        await visiblePoster("rail5");
        await browserKey("ArrowUp", 38, "rail3");
        await visiblePoster("rail3");
        assert.deepEqual(await js("window.visits"), ["rail5"]);
        console.log(host, "clipped end, sticky header, short row and Back passed");
        // Details can reset a carousel behind the panel. Returning focus
        // to an invisible link would silently consume the next OK.
        for (const mode of ["same", "site", "reused", "route"]) {
            await js(`{
                document.body.innerHTML = '<section style="display:flex;overflow:auto;width:220px">' +
                    '<a id="prev" style="flex:none;width:180px;height:110px" href="${prefix}51">Previous</a>' +
                    '<a id="last" style="flex:none;width:180px;height:110px" href="${prefix}52">Last</a>' +
                    '</section><button id="browse">Browse</button>';
                window.visits = [];
                const poster = document.querySelector("#last");
                poster.onclick = e => {
                    e.preventDefault();
                    window.visits.push(poster.pathname);
                    const panel = document.createElement("div");
                    panel.setAttribute("aria-modal", "true");
                    panel.setAttribute("role", "dialog");
                    panel.innerHTML = '<button id="dismiss">Close</button>';
                    document.body.append(panel);
                    panel.onkeydown = key => {
                        if (key.key !== "Escape") return;
                        panel.remove();
                        if ("${mode}" === "site") document.querySelector("#browse").focus();
                    };
                    panel.firstChild.focus();
                    document.querySelector("section").scrollLeft = 0;
                    if ("${mode}" === "reused") poster.href = "${prefix}53";
                    if ("${mode}" === "route") history.replaceState({}, "", "/browse");
                };
                document.querySelector("#prev").focus();
            }`);
            await paintShelf();
            await browserKey("ArrowRight", 39, "last");
            assert(await rendered("last"));
            await browserKey("Enter", 13, "dismiss");
            await paintShelf();
            assert.equal(await js("document.querySelector('section').scrollLeft"), 0);
            const expected = mode === "same" ? "last" : mode === "site" ? "browse" : "";
            await browserKey("Escape", 27, expected);
            await paintShelf();
            assert.equal(await js("document.activeElement.id"), expected);
            assert.deepEqual(await js("window.visits"), [prefix + "52"]);
            if (mode === "same") {
                assert(await rendered("last"), host + " invisible opener after Back");
                await browserKey("Enter", 13, "dismiss");
                assert.deepEqual(await js("window.visits"), [prefix + "52", prefix + "52"]);
                await browserKey("Escape", 27, "last");
            } else {
                assert.equal(await js("document.querySelector('section').scrollLeft"), 0);
            }
        }
        console.log(host, "dialog return after shelf reset passed");
        // Results mount below the fold after Back closes the keyboard.
        // Their arrival must not move focus. A fresh Down should reveal them.
        const joynResults = host === "www.joyn.at";
        const wideSearch = joynResults || host === "www.disneyplus.com";
        await js(`{
            history.replaceState({}, "", "${route}");
            document.body.innerHTML = '<main data-testid="SRCHPM" style="overflow:auto;height:255px">' +
                '<form class="searchInput" action="/search" method="get">' +
                '<input type="search" style="width:${wideSearch ? 480 : 150}px" id="${fieldId}" name="${fieldName}" data-testid="SRCHINP">' +
                '</form><div style="height:260px">Search library</div><section style="display:flex"></section></main>';
            window.visits = [];
            document.querySelector("main").onclick = e => { e.preventDefault(); window.visits.push(e.target.id); };
            document.querySelector("form").onsubmit = e => { e.preventDefault(); window.visits.push("submit"); };
            const input = document.querySelector("input");
            input.oninput = () => {
                window.showResults = () => new Promise(resolve => requestAnimationFrame(() => {
                    document.querySelector("section").innerHTML = [0,1,2].map(i =>
                        '<div data-testid="CS" style="position:relative;width:160px;height:110px">' +
                        '<a id="late'+i+'" data-testid="SRCHCRESSTD-Series" href="${joynResults ? "/serien/" : prefix}'+i+
                        '" style="display:block;${joynResults ? "width:0;height:0" : "height:110px"}"><span style="position:absolute;inset:0">Series</span></a></div>').join("");
                    resolve(true);
                }));
            };
            input.focus();
        }`);
        await paintShelf();
        await typeKeys(fieldId, "Enter", "Enter", "Escape");
        assert(!await searchBoard() && await js('document.activeElement.value === "q" && !document.querySelector("section a")'));
        await js("window.showResults()");
        await paintShelf();
        assert.equal(await js("document.activeElement.id"), fieldId);
        assert(await js(`document.querySelector("section").getBoundingClientRect().top >=
            document.querySelector("main").getBoundingClientRect().bottom`));
        if (wideSearch) {
            // Expanded suggestions still own Down, even after the grid arrives.
            await js(`document.activeElement.setAttribute("aria-expanded", "true");
                document.activeElement.onkeydown = e => {
                    if (e.key === "ArrowDown") { e.preventDefault(); window.suggestionKey = true; }
                }; true`);
            await typeKeys(fieldId, "ArrowDown");
            assert(await js("window.suggestionKey"));
            await js('document.activeElement.removeAttribute("aria-expanded"); document.activeElement.onkeydown = null');
        }
        await typeKeys("late0", "ArrowDown");
        await paintShelf();
        assert(await js(`(() => {
            const link = document.activeElement;
            const r = link.parentElement.getBoundingClientRect();
            const ring = document.documentElement.querySelector(":scope > div[aria-hidden=true]")?.getBoundingClientRect();
            return ring && ring.left === r.left && ring.top === r.top && ring.width === r.width && ring.height === r.height &&
                link.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2));
        })()`));
        await typeKeys("late1", "ArrowRight");
        await typeKeys(fieldId, "ArrowUp", "Enter");
        assert(await searchBoard());
        await typeKeys(fieldId, "Escape");
        assert(!await searchBoard() && await js('document.activeElement.value === "q" && !window.visits.length'));
        await js(`history.replaceState({}, "", ${JSON.stringify(originalPath)})`);
        console.log(host, "async results and query re-entry passed");
        // Back can rebuild another shelf with the same film before the
        // shelf we left. Its first matching URL is not our occurrence.
        for (const mode of ["reordered", "unnamed", "ambiguous", "duplicate-id", "site", "arrow", "unique"]) {
            await js(`{
                const mode = "${mode}";
                const link = (id, number) => '<a id="'+id+'" style="width:155px;height:85px" href="${prefix}'+number+'">'+id+'</a>';
                const row = (name, cards) => '<section style="display:flex;gap:12px" ' +
                    (mode === "unnamed" || mode === "unique" ? "" : 'id="'+name+'"') + '>'+cards+'</section>';
                const home = row("favorites", link("start",41) + link("picked",42) + link("next",43));
                const other = row("popular", link("first",44) + link("copy",mode === "unique" ? 46 : 42) + link("wrong",45));
                document.body.innerHTML = '<main>'+home+other+'</main>';
                const main = document.querySelector("main");
                window.visits = [];
                window.returned = [];
                main.onclick = event => {
                    event.preventDefault();
                    window.visits.push(event.target.id);
                    if (event.target.id !== "picked") return;
                    history.pushState({}, "", "/details");
                    main.innerHTML = '<button id="info">Details</button>';
                    main.firstChild.focus();
                    window.addEventListener("popstate", () => {
                        main.innerHTML = other;
                        main.addEventListener("focusin", e => window.returned.push(e.target.id));
                        if (mode === "site") document.getElementById("first").focus();
                    }, {once:true});
                };
                window.finishShelves = () => {
                    if (mode === "duplicate-id") main.insertAdjacentHTML("beforeend", row("favorites", ""));
                    main.insertAdjacentHTML("beforeend", mode === "ambiguous" ?
                        row("favorites", link("second",42)+link("picked",42)+link("next",43)) : home);
                };
                document.getElementById("start").focus();
            }`);
            await paintShelf();
            await browserKey("ArrowRight", 39, "picked");
            assert(await rendered("picked"));
            await browserKey("Enter", 13, "info");
            await browserKey("Escape", 27, mode === "site" ? "first" : "");
            if (mode === "arrow") await browserKey("ArrowRight", 39, "first");
            // Leave enough time for two restore attempts on the partial catalog.
            await js("new Promise(r => setTimeout(r, 200))");
            await js("window.finishShelves()");
            await js("new Promise(r => setTimeout(r, 200))");
            const restored = mode === "reordered" || mode === "unique";
            const moved = mode === "site" || mode === "arrow";
            const from = restored ? "picked" : moved ? "first" : "";
            const to = restored ? "next" : moved ? "copy" : "first";
            assert.deepEqual(await js("window.returned"), from ? [from] : [], host+" Back: "+mode);
            if (mode === "site") assert.equal(await js("document.activeElement.id"), "first");
            else if (from) assert(await rendered(from), host+" missing outline: "+mode);
            else assert(!await hasRing() && await js("document.activeElement === document.body"));
            await browserKey("ArrowRight", 39, to);
            assert(await rendered(to));
            assert.deepEqual(await js("window.visits"), ["picked"]);
            await browserKey("Enter", 13, to);
            assert.deepEqual(await js("window.visits"), ["picked", to]);
        }
        console.log(host, "delayed Back, matching shelf, ambiguous copies and next tile passed");
        page.debugger.detach();
        console.log(host, "dynamic shelf, recycled OK, Back and focus ownership passed");
        // A provider sidebar, a shorter middle shelf and an asynchronous detail route.
        await js(`{
            const row = ids => '<section style="display:flex;gap:14px;width:345px;overflow:auto">' +
                ids.map(id => '<div data-testid="card" style="flex:none;width:155px;height:110px">' +
                '<a style="display:block;height:85px" id="p' + id + '" href="${prefix}' + id +
                '">Film</a><button>Share</button></div>').join("") + '</section>';
            const home = '<nav style="float:left;width:110px;height:360px"><a id="browse" href="/">Home</a>' +
                '<br><a id="search" href="/search">Search</a></nav>' + row([1,2,3]) + row([4]) + row([5,6,7]);
            document.body.innerHTML = home;
            document.querySelector("#p1").focus();
            document.querySelector("#p7").onclick = e => {
                e.preventDefault();
                history.pushState({}, "", "/details");
                document.body.innerHTML = '<button id="play">Play</button>';
            };
            window.addEventListener("popstate", () => {
                document.body.innerHTML = "";
                setTimeout(() => {
                    const held = new KeyboardEvent("keydown", {key:"Escape", repeat:true, bubbles:true, cancelable:true});
                    document.body.dispatchEvent(held);
                    window.heldBackConsumed = held.defaultPrevented;
                }, 75);
                setTimeout(() => document.body.innerHTML = home, 150);
            }, {once:true});
        }`);
        await key("ArrowLeft", "browse");
        await key("ArrowUp", "browse");
        await key("ArrowDown", "search");
        await key("ArrowDown", "search");
        await key("ArrowRight", "p1");
        assert.equal(await js('document.documentElement.querySelector(":scope > div[aria-hidden=true]").style.height'), "110px");
        await key("ArrowRight", "p2");
        await key("ArrowRight", "p3");
        await js(`document.body.insertAdjacentHTML("beforeend",
            '<button aria-label="Search" id="extra" style="position:absolute;top:24px;left:480px">Search</button>')`);
        await key("ArrowRight", "p3");
        await js('document.querySelector("#extra").remove()');
        await key("ArrowDown", "p4");
        await key("ArrowDown", "p7");
        await key("ArrowUp", "p4");
        await key("ArrowUp", "p3");
        await key("ArrowDown", "p4");
        await key("ArrowDown", "p7");
        page.focus();
        page.debugger.attach();
        await browserKey("Enter", 13, "");
        await js('document.querySelector("#play").focus()');
        await js('document.body.insertAdjacentHTML("beforeend", "<video controls style=width:92vw;height:75vh></video>")');
        await key("Escape", "play", false);
        await js('document.querySelector("video").remove()');
        await browserKey("Escape", 27, "p7");
        assert(await js("window.heldBackConsumed"));
        page.debugger.detach();
        await key("ArrowUp", "p4");
        await key("ArrowUp", "p3");
        await key("Escape", "p3", false);
        // Use actual browser key defaults: dispatchEvent alone cannot detect
        // a native scroll that leaves focus on the previous row.
        await js(`document.body.innerHTML = '<div id="catalog"></div>';
            document.body.style.margin = "0";
            document.querySelector("#catalog").innerHTML = Array.from({length: 6}, (_, i) =>
                '<section style="height:340px;padding-top:12px"><button id="title' + i +
                '" style="width:160px;height:80px">Title</button></section>').join("")`);
        page.focus();
        const paint = () => js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))");
        await paint();
        page.debugger.attach();
        async function arrow(direction, expected) {
            const params = {key: direction, code: direction, windowsVirtualKeyCode: direction === "ArrowUp" ? 38 : 40};
            for (const type of ["keyDown", "keyUp"])
                await page.debugger.sendCommand("Input.dispatchKeyEvent", {...params, type});
            await paint();
            assert.equal(await js("document.activeElement.id"), "title" + expected, host + " " + direction);
            assert(await js(`(() => {
                const el = document.activeElement, r = el.getBoundingClientRect();
                return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2));
            })()`), "Focus should be visible");
        }
        for (const nested of [false, true]) {
            if (nested) await js('document.querySelector("#catalog").style.cssText = "height:270px;overflow:auto"');
            const offset = nested ? 'document.querySelector("#catalog").scrollTop' : 'scrollY';
            await js('document.querySelector("#title0").focus()');
            for (let i = 1; i < 6; i++) await arrow("ArrowDown", i);
            const bottom = await js(offset);
            assert(bottom > 0);
            await arrow("ArrowDown", 5);
            await js("new Promise(r => setTimeout(r, 200))");
            assert.equal(await js(offset), bottom, "No free scrolling past the final card");
            for (let i = 4; i >= 0; i--) await arrow("ArrowUp", i);
            await arrow("ArrowUp", 0);
            // Simulate scrolling with the air mouse while focus stays at the top.
            await js(nested ? offset + " = 1408" : "window.scrollTo(0, 1408)");
            await arrow("ArrowUp", 4);
            await arrow("ArrowUp", 3);
            await js('document.querySelector("#title0").scrollIntoView()');
        }
        await js(`document.querySelector("#catalog").removeAttribute("style");
            document.body.insertAdjacentHTML("afterbegin",
                '<header style="position:sticky;top:0;background:white;z-index:1;height:85px"><button id="nav">Browse</button></header>');
            window.scrollTo(0, 1140);
            document.querySelector("#title4").focus({preventScroll:true})`);
        await arrow("ArrowUp", 3);
        await arrow("ArrowUp", 2);
        // A muted, decorative preview must not switch off catalog navigation.
        await js(`document.body.insertAdjacentHTML("beforeend",
            '<video muted autoplay aria-hidden="true" style="position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none"></video>');
            Object.defineProperty(document.querySelector("video"), "paused", {value: false}); true`);
        await arrow("ArrowUp", 1);
        await arrow("ArrowUp", 0);
        await key("ArrowUp", "nav");
        await js("window.scrollTo(0, 1150)");
        await arrow("ArrowUp", 4);
        await arrow("ArrowUp", 3);
        page.debugger.detach();
        console.log(host, "offline navigation passed");
    }
    app.quit();
}).catch(error => { console.error(error); app.exit(1); });
