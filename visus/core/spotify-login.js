// Spotify sign-in only. Edit the site's focused input in place: no copy of
// the field value, no logging, no messages to Core, no automatic submission.
(() => {
    const google = location.origin === "https://accounts.google.com";
    if (window !== top || (!google && location.origin !== "https://accounts.spotify.com")) return;
    const login = () => google
        ? /^\/(?:v3\/signin|signin(?:\/v2)?)\/(?:identifier|challenge)(?:\/|$)/.test(location.pathname)
        : /^\/(?:[a-z]{2}(?:-[a-z]{2})?\/)?login(?:\/|$)/i.test(location.pathname);
    if (google && !login()) return;
    const fields = 'input#username,input[autocomplete=username],input[type=email],input[type=password],' +
        'input[autocomplete=one-time-code],input[inputmode=numeric],input[data-testid=login-username],' +
        'input#identifierId,input[type=tel]';
    const controls = fields + ',button,a[href],input[type=submit]';
    const letters = "1234567890qwertzuiopasdfghjklöyxcvbnmüäß";
    const symbols = "1234567890!#$%&'()*+,-/:;<=>?[\\]^_`{|}~\"";
    let host, panel, selected, caps, special, field, marked;
    const visible = el => !el.matches(':disabled,[readonly],[type=hidden],[aria-disabled=true]') &&
        !el.closest('[inert],[hidden],[aria-hidden=true]') && el.getClientRects().length &&
        el.checkVisibility({opacityProperty:true, visibilityProperty:true});
    const blocked = () => !login() ||
        [...document.querySelectorAll('dialog[open],[aria-modal=true],[role=dialog],#onetrust-banner-sdk')]
            .some(visible);

    function close() {
        host?.remove();
        host = panel = field = null;
    }
    function keys() {
        const chars = special ? symbols : caps ? letters.replace(/[a-zäöü]/g, c => c.toUpperCase()) : letters;
        return [...chars, "@", ".", "-", "_", "+", "Space", "Shift", special ? "ABC" : "#+=",
            "Erase", "Done"];
    }
    function draw() {
        const labels = keys();
        panel.replaceChildren();
        labels.forEach((label, index) => {
            const key = document.createElement("span");
            key.textContent = label;
            if (index === selected) key.className = "chosen";
            key.addEventListener("mousedown", event => event.preventDefault());
            key.addEventListener("click", event => {
                if (event.isTrusted) choose(index);
            });
            panel.append(key);
        });
    }
    function choose(index) {
        if (!field || field !== document.activeElement || !visible(field) || blocked()) return close();
        selected = index;
        const key = keys()[index];
        if (key === "Done") return close();
        if (key === "Shift") { special = false; caps = !caps; }
        else if (key === "#+=" || key === "ABC") special = !special;
        else if (key === "Erase") document.execCommand("delete");
        else document.execCommand("insertText", false, key === "Space" ? " " : key);
        if (panel) draw();
    }
    function open(input) {
        field = input;
        selected = input.matches('[inputmode=numeric],[autocomplete=one-time-code],[type=tel]') ? 0 : 10;
        caps = special = false;
        host = document.createElement("div");
        host.id = "visus-login-keyboard";
        const root = host.attachShadow({mode:"closed"});
        const style = document.createElement("style");
        style.textContent = `
            :host { all: initial; position: fixed; z-index: 2147483647;
                bottom: 2vh; left: 13vw; width: 74vw; box-sizing: border-box;
                padding: 2vh 1.5vw; border: 1px solid #41627b; border-radius: 1vw;
                background: #0c1726; color: white; font: 500 1.3vw system-ui; }
            div { display: grid; grid-template-columns: repeat(10,1fr); gap: .75vh; margin-top: 1.4vh; }
            span { display:grid; place-items:center; background:#1b3046; border-radius:.5vw;
                height:6.5vh; font-size:1.55vw; cursor:pointer; }
            span:last-child { background:#22577d; }
            span.chosen { background:#bcecff; color:#082136; }
        `;
        panel = document.createElement("div");
        root.append(style, "OK · Type     /     Back or Done · Close keyboard", panel);
        document.body.append(host);
        draw();
        if (input.getBoundingClientRect().bottom >= host.getBoundingClientRect().top)
            input.scrollIntoView({block:"start", behavior:"instant"});
    }
    function focus(el) {
        el.focus({preventScroll:true});
        el.scrollIntoView({block:"nearest", behavior:"instant"});
        mark();
    }
    // Virtual keyboards detach between button presses on Wayland. Chrome
    // keeps the active element but :focus can stop matching between keys.
    function mark() {
        const active = document.activeElement;
        const next = login() && active?.matches(controls) ? active : null;
        if (next === marked) return;
        marked?.removeAttribute("data-visus-login-focus");
        marked = next;
        marked?.setAttribute("data-visus-login-focus", "");
    }
    function setup() {
        const style = document.createElement("style");
        style.textContent = 'html[data-visus-login] [data-visus-login-focus] {' +
            'outline: max(3px,.22vw) solid #9de4ff !important; outline-offset: 4px !important;' +
            (google ? 'box-shadow: 0 0 0 8px #112c45 !important;' : '') + '}';
        document.head.append(style);
        let last;
        function sync() {
            if (field && (!field.isConnected || !visible(field) || blocked())) close();
            document.documentElement.toggleAttribute("data-visus-login", login());
            if (blocked()) return;
            const input = [...document.querySelectorAll(fields)].find(visible);
            if (input && input !== last && document.activeElement === document.body) focus(input);
            last = input;
            mark();
        }
        sync();
        new MutationObserver(sync).observe(document.body, {subtree:true, childList:true,
            attributes:true, attributeFilter:["hidden","aria-hidden","disabled","readonly"]});
        window.navigation?.addEventListener("currententrychange", () => {
            close();
            sync();
        });
        window.addEventListener("pagehide", close);
        window.addEventListener("focusin", event => {
            if (field && event.target !== field) close();
            mark();
        }, true);
        window.addEventListener("keydown", event => {
            if (!event.isTrusted || event.altKey || event.ctrlKey || event.metaKey ||
                    event.shiftKey || event.isComposing || blocked()) return;
            const key = event.key, active = document.activeElement;
            const direction = ["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(key);
            if (field) {
                if (!direction && key !== "Enter" && key !== "Escape") return;
                event.preventDefault();
                event.stopImmediatePropagation();
                if (key === "Escape") return close();
                if (key === "Enter") {
                    if (!event.repeat) choose(selected);
                    return;
                }
                if (key === "ArrowLeft" && selected % 10) selected--;
                if (key === "ArrowRight" && selected % 10 !== 9) selected++;
                if (key === "ArrowUp" && selected >= 10) selected -= 10;
                if (key === "ArrowDown" && selected + 10 < keys().length) selected += 10;
                draw();
            } else if (key === "Enter" && active.matches(fields) && visible(active)) {
                event.preventDefault();
                event.stopImmediatePropagation();
                if (!event.repeat) open(active);
            } else if (key === "ArrowDown" || key === "ArrowUp") {
                const list = [...document.querySelectorAll(controls)].filter(visible);
                // Put Next immediately after the field, before help and
                // policy links. Only OK activates the native Google button.
                if (google) {
                    const primary = list.find(el => el.matches("#identifierNext button,#passwordNext button"));
                    const input = list.find(el => el.matches(fields));
                    if (primary && input) {
                        list.splice(list.indexOf(primary), 1);
                        list.splice(list.indexOf(input) + 1, 0, primary);
                    }
                }
                const index = list.indexOf(active);
                const next = index < 0 ? list.find(el => el.matches(fields)) :
                    list[index + (key === "ArrowDown" ? 1 : -1)];
                if (!next && index < 0) return;
                event.preventDefault();
                event.stopImmediatePropagation();
                if (next) focus(next);
            }
        }, true);
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup, {once:true});
    else setup();
})();
