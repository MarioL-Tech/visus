// Spotify/Netflix search and sign-in, Prime/Disney+/Joyn search only. Edit in place: no copy of
// the field value, no logging, no messages to Core, no automatic submission.
// Netflix can switch between login and catalog without reloading. Keep the
// two keyboards' route checks, fields and focus handling independent.
["search", "login"].forEach(mode => {
    const search = mode === "search";
    const netflix = location.origin === "https://www.netflix.com";
    const prime = search && location.origin === "https://www.primevideo.com";
    const disney = search && location.origin === "https://www.disneyplus.com";
    const joyn = search && location.origin === "https://www.joyn.at";
    const catalogSearch = search && (netflix || prime || disney || joyn);
    const spotifyOrigin = search ? "https://open.spotify.com" : "https://accounts.spotify.com";
    if (window !== top || (!netflix && !prime && !disney && !joyn && location.origin !== spotifyOrigin)) return;
    function catalog() {
        const path = location.pathname;
        if (joyn) return /^\/suche\/?$/.test(path);
        if (disney) return /^\/(?:[a-z]{2}(?:-[a-z]{2})?\/)?search\/?$/i.test(path);
        if (prime) return /^\/(?:search|storefront(?:\/[^/]+)?)?\/?$/.test(path);
        return !netflix || /^\/(?:[a-z]{2}(?:-[a-z]{2})?\/)?(?:browse|search)\/?$/i.test(path);
    }
    const login = netflix
        ? () => /^\/(?:[a-z]{2}(?:-[a-z]{2})?\/)?login\/?$/i.test(location.pathname)
        : () => /^\/(?:[a-z]{2}(?:-[a-z]{2})?\/)?login(?:\/|$)/i.test(location.pathname);
    // Catalog navigation must never handle arrows inside the keyboard.
    if (netflix && !search) window.visusLoginActive = login;
    const searchFields = prime ? 'input#pv-search-nav[type=search][name=phrase]'
        : joyn ? '[data-testid="SRCHPM"] input[type=search][data-testid="SRCHINP"]' +
          ':not([inputmode=numeric],[autocomplete=one-time-code],[maxlength="1"])'
        : disney ? 'input:is([type=search],[role=searchbox],#search-input,[data-testid="search-input"])' +
          ':is([type=search],[type=text],:not([type])):not([inputmode=numeric],[autocomplete=one-time-code],[maxlength="1"])'
        : netflix
        ? '.searchInput input[name=searchInput]:is([type=search],[type=text],:not([type]))' +
          ':not([inputmode=numeric],[autocomplete=one-time-code])'
        : 'form[role=search] input:is([type=search],[type=text],:not([type]))';
    const fields = search ? searchFields
        : netflix
        ? 'input[name=userLoginId]:is([type=text],[type=email],[type=tel]),input[name=password][type=password]'
        : 'input#username,input[autocomplete~=username],input[autocomplete~=email],' +
          'input[type=email],input[type=password],' +
          'input[autocomplete=one-time-code],input[inputmode=numeric],input[data-testid=login-username],' +
          'input[type=tel]';
    const controls = fields + ',button,a[href],input[type=submit]';
    const letters = "1234567890qwertzuiopasdfghjklöyxcvbnmüäß";
    const symbols = "1234567890!#$%&'()*+,-/:;<=>?[\\]^_`{|}~\"";
    let host, panel, selected, caps, special, field, marked;
    // Prime's header uses a GET form with a reset button but no submit
    // button. Check the actual owner and resolved destination again on OK.
    function primeSearch(input) {
        const form = input?.form;
        return input?.matches(fields) && form && form === input.closest("form") &&
            form.method === "get" && form.action === location.origin + "/search" &&
            !form.target && !input.matches("[inputmode=numeric],[autocomplete=one-time-code]");
    }
    const visible = el => !el.matches(':disabled,[readonly],[type=hidden],[aria-disabled=true]') &&
        !el.closest('[inert],[hidden],[aria-hidden=true]') && el.getClientRects().length &&
        el.checkVisibility({opacityProperty:true, visibilityProperty:true});
    const blocked = () => (search ? !catalog() || document.fullscreenElement : !login()) || window.visusConsentPending?.(host) ||
        [...document.querySelectorAll('dialog[open],[aria-modal=true],[role=dialog],#onetrust-banner-sdk,#onetrust-pc-sdk')]
            .some(visible);

    const firstField = () => [...document.querySelectorAll(fields)].find(visible);
    if (disney || joyn) window.visusCatalogSearch = el => el.matches(fields) && visible(el) && !blocked();

    // Only monitor CSS changes while typing or finishing a Back press.
    // Keep the dismissed field's identity, never a copy of the query.
    let dismissed;
    function checkPrompt() {
        const input = field || dismissed;
        if (input && (blocked() || (prime && !primeSearch(input)) ||
                (search && (!input.isConnected || !input.matches(fields) || !visible(input))) ||
                (dismissed && input !== document.activeElement))) close();
    }
    const promptChanges = new MutationObserver(checkPrompt);
    function removeBoard() {
        host?.remove();
        host = panel = field = null;
    }
    function close() {
        promptChanges.disconnect();
        document.removeEventListener("transitionend", checkPrompt, true);
        document.removeEventListener("animationend", checkPrompt, true);
        dismissed = null;
        removeBoard();
    }
    function keys() {
        const chars = special ? symbols : caps ? letters.replace(/[a-zäöü]/g, c => c.toUpperCase()) : letters;
        return [...chars, "@", ".", "-", "_", "+", "Space", "Shift", special ? "ABC" : "#+=",
            "Erase", prime ? "Search" : "Done"];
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
        if (key === "Search") {
            if (!primeSearch(field)) return close();
            const form = field.form;
            close();
            form.requestSubmit();
            return;
        }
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
        host.id = search ? "visus-search-keyboard" : "visus-login-keyboard";
        const root = host.attachShadow({mode:"closed"});
        const style = document.createElement("style");
        style.textContent = `
            :host { all: initial; position: fixed; z-index: 2147483647;
                bottom: 2vh; left: 13vw; width: 74vw; box-sizing: border-box;
                padding: 2vh 1.5vw; border: 1px solid #41627b; border-radius: 1vw;
                background: #0c1726; color: white; font: 500 1.3vw system-ui; }
            div { display: grid; grid-template-columns: repeat(10,1fr); gap: .75vh; margin-top: 1.4vh; }
            span { display:grid; place-items:center; background:#1b3046; border-radius:.5vw;
                height:${search ? 5 : 6.5}vh; font-size:1.55vw; cursor:pointer; }
            span:last-child { background:#22577d; }
            span.chosen { background:#bcecff; color:#082136; }
        `;
        panel = document.createElement("div");
        root.append(style, prime ? "OK · Type     /     Back · Close     /     Search · Submit"
                                 : "OK · Type     /     Back or Done · Close keyboard", panel);
        // A transformed Spotify body makes fixed children relative to the
        // full page. Keep the keyboard anchored to the viewport instead.
        const mount = netflix && !search ? document.body : document.documentElement;
        mount.append(host);
        promptChanges.observe(document.body, {subtree:true, attributes:true, childList:search,
            attributeFilter:["style","class","open","aria-modal","hidden","disabled","readonly","type",
                "name","inputmode","autocomplete","role","aria-hidden","inert","action","method","target","form","id",
                "maxlength","data-testid"]});
        document.addEventListener("transitionend", checkPrompt, true);
        document.addEventListener("animationend", checkPrompt, true);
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
        // A live search can replace the input and focus its submit button
        // during choose(). Don't let the same OK press submit the new form.
        let editingOK = false;
        window.addEventListener("keydown", handleKey, true);
        window.addEventListener("pagehide", close);
        // Search is live: providers update the route while typing. Never
        // auto-focus an input, take over catalog keys or reset on URL changes.
        if (search) {
            if (catalogSearch) {
                window.navigation?.addEventListener("currententrychange", checkPrompt);
                window.addEventListener("keyup", event => {
                    if (dismissed && event.isTrusted && event.key === "Escape") close();
                }, true);
                window.addEventListener("blur", () => { if (dismissed) close(); });
            }
            window.addEventListener("focusout", () => {
                if (dismissed) close();
                if (field) queueMicrotask(() => {
                    if (field && field !== document.activeElement) close();
                });
            }, true);
            return;
        }
        const style = document.createElement("style");
        style.textContent = 'html[data-visus-login] [data-visus-login-focus] {' +
            'outline: max(3px,.22vw) solid #9de4ff !important; outline-offset: 4px !important;}';
        document.head.append(style);
        let last;
        function sync() {
            if (!login() && !document.documentElement.hasAttribute("data-visus-login")) return;
            if (field && (!field.isConnected || !visible(field) || blocked())) close();
            document.documentElement.toggleAttribute("data-visus-login", login());
            if (blocked()) return;
            const input = firstField();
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
        window.addEventListener("focusin", event => {
            if (field && event.target !== field) close();
            mark();
        }, true);
        // A field can blur to the page body without a subsequent focusin.
        // Keep the keyboard across window focus changes that retain the input.
        window.addEventListener("focusout", () => {
            if (!field && !marked) return;
            queueMicrotask(() => {
                if (field && field !== document.activeElement) close();
                mark();
            });
        }, true);
        // In pointer mode the G20S sends a click instead of Enter.
        window.addEventListener("click", event => {
            const input = event.target;
            if (event.isTrusted && event.button === 0 && !field && input === document.activeElement &&
                    input.matches(fields) && visible(input) && !blocked()) open(input);
        }, true);
        function handleKey(event) {
            if (dismissed && event.isTrusted && !event.repeat) close();
            if (!event.isTrusted || event.altKey || event.ctrlKey || event.metaKey ||
                    event.shiftKey || event.isComposing) return;
            // Chromium otherwise clears type=search on the first repeated
            // Escape. Never swallow a separate Back or follow a new field.
            if (dismissed && event.key === "Escape" && event.repeat) {
                checkPrompt();
                if (dismissed && event.target === dismissed) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                }
                return;
            }
            if (search && event.key === "Enter") {
                if (!event.repeat) editingOK = false;
                else if (editingOK && !field && !blocked()) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    return;
                }
            }
            if (search && !field && (event.key !== "Enter" || !document.activeElement?.matches(fields))) return;
            if (prime && !field && !primeSearch(document.activeElement)) return;
            if (blocked()) return;
            const key = event.key, active = document.activeElement;
            const direction = ["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(key);
            if (field) {
                if (!direction && key !== "Enter" && key !== "Escape") return;
                event.preventDefault();
                event.stopImmediatePropagation();
                if (key === "Escape") {
                    if (catalogSearch && !event.repeat && field === active && event.target === field) {
                        dismissed = field;
                        removeBoard();
                        checkPrompt();
                    } else close();
                    return;
                }
                if (key === "Enter") {
                    if (!event.repeat) {
                        editingOK = search;
                        choose(selected);
                    }
                    return;
                }
                if (key === "ArrowLeft" && selected % 10) selected--;
                if (key === "ArrowRight" && selected % 10 !== 9) selected++;
                if (key === "ArrowUp" && selected >= 10) selected -= 10;
                if (key === "ArrowDown" && selected + 10 < keys().length) selected += 10;
                draw();
            } else if (key === "Enter") {
                // A page update can drop focus without replacing the input.
                // Recover only from the body. Keep native button activation.
                const input = active === document.body ? firstField() : active;
                if (!input?.matches(fields) || !visible(input)) return;
                event.preventDefault();
                event.stopImmediatePropagation();
                if (event.repeat) return;
                if (active !== input) focus(input);
                if (document.activeElement === input && !blocked() && visible(input)) open(input);
            } else if (key === "ArrowDown" || key === "ArrowUp") {
                const list = [...document.querySelectorAll(controls)].filter(visible);
                const index = list.indexOf(active);
                const next = index < 0 ? list.find(el => el.matches(fields)) :
                    list[index + (key === "ArrowDown" ? 1 : -1)];
                if (!next && index < 0) return;
                event.preventDefault();
                event.stopImmediatePropagation();
                if (next) focus(next);
            }
        }
    }
    // At document start search must register before catalog navigation
    // so arrows inside the keyboard never move through the results.
    if (!search && document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup, {once:true});
    else setup();
});
