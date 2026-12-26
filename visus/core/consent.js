// Managed top-level pages only. Move focus among the provider's own
// consent controls. Never infer a preferred choice from labels or IDs.
(() => {
    if (window !== top) return;
    const catalog = ["https://www.netflix.com", "https://www.primevideo.com",
        "https://www.disneyplus.com", "https://www.joyn.at"].includes(location.origin);
    const containers = [
        "#onetrust-pc-sdk", "#onetrust-banner-sdk", "#sp-cc", "#consent-page",
        "#cookie-banner", "#cookie-consent", "#didomi-host", "#usercentrics-root",
        '[role=dialog][aria-label*="cookie" i]', '[role=dialog][id*="consent" i]',
        '[aria-modal=true][aria-labelledby*="cookie" i]', '[data-testid="cookie-banner"]'
    ].join(",");
    const modal = '[aria-modal=true],dialog[open]';
    const priority = el => el.matches(modal) ? 2 : el.id === "onetrust-pc-sdk" ? 1 : 0;
    const controls = 'button,a[href],input:is([type=button],[type=submit],[type=checkbox],[type=radio]),' +
        '[role=button],[role=checkbox],[role=switch],[role=radio],[role=tab]';
    const visible = el => !el.closest('[inert],[hidden],[aria-hidden=true]') &&
        el.checkVisibility({opacityProperty:true, visibilityProperty:true});
    const inPrompt = el => el.closest(containers) || el.getRootNode().host?.matches(containers);
    function activeControl() {
        const active = document.activeElement;
        return active?.shadowRoot?.activeElement || active;
    }
    function exposed(el, x, y, keyboard) {
        const tree = el.getRootNode();
        const hit = document.elementFromPoint(x, y);
        if (keyboard && hit === keyboard) return true;
        if (tree.host && hit !== tree.host) return false;
        return el.contains(tree.host ? tree.elementFromPoint(x, y) : hit);
    }
    // Only reveal controls clipped vertically by a scroll pane inside the
    // prompt. Never scroll the catalog or treat an overlay as a scroll pane.
    function clippingPane(el, root, y) {
        for (let pane = el.parentElement; pane; pane = pane.parentElement) {
            const r = pane.getBoundingClientRect();
            if ((y < r.top || y >= r.bottom) && pane.scrollHeight > pane.clientHeight &&
                    ["auto","scroll"].includes(getComputedStyle(pane).overflowY) &&
                    exposed(pane, r.left + r.width / 2, r.top + r.height / 2)) return pane;
            if (pane === root) break;
        }
    }
    function choices(keyboard) {
        // Preferences can leave a fully hit-testable banner underneath.
        // querySelectorAll returns document order, regardless of selector order.
        const roots = [...document.querySelectorAll(containers)];
        roots.sort((a,b) => priority(b) - priority(a));
        for (const host of roots) {
            if (!visible(host) && !(host.shadowRoot && getComputedStyle(host).display === "contents")) continue;
            const scope = host.shadowRoot || host;
            const root = [...scope.querySelectorAll(modal)].find(visible) || scope;
            const items = [];
            for (const el of root.querySelectorAll(controls)) {
                if (!visible(el) || el.matches(':disabled,[aria-disabled=true]') || el.querySelector(controls)) continue;
                const r = el.getBoundingClientRect();
                const x = r.left + r.width / 2, y = r.top + r.height / 2;
                if (r.width < 3 || r.height < 3) continue;
                let pane;
                if (!exposed(el, x, y, keyboard)) {
                    pane = clippingPane(el, root, y);
                    if (!pane) continue;
                }
                items.push({el, x, y, r, pane});
            }
            if (items.length) return items;
        }
        return [];
    }
    // A late banner may be behind the login keyboard. Let the isolated
    // login adapter uncover it before normal hit testing and focus movement.
    window.visusConsentPending = keyboard => choices(keyboard).length > 0;
    // Wayland virtual keyboards can detach after each key. Keep the ring
    // while the same element remains active, even if :focus stops matching.
    let marked;
    const style = document.createElement("style");
    style.textContent = "[data-visus-consent-focus]{outline:5px solid #9de4ff!important;" +
        "outline-offset:2px!important;box-shadow:0 0 0 9px #06192d!important}";
    function clear() {
        marked?.removeAttribute("data-visus-consent-focus");
        marked = null;
    }
    function highlight({el, pane, y}) {
        if (pane) {
            const r = pane.getBoundingClientRect();
            pane.scrollBy({top:y - r.top - r.height / 2, behavior:"instant"});
            const moved = el.getBoundingClientRect();
            if (!exposed(el, moved.left + moved.width / 2, moved.top + moved.height / 2)) return;
        }
        if (activeControl() !== el) {
            const temporary = !el.hasAttribute("tabindex") && el.tabIndex < 0;
            if (temporary) el.tabIndex = -1;
            el.focus({preventScroll:true});
            if (temporary) el.addEventListener("blur", () => {
                if (el.getAttribute("tabindex") === "-1" && activeControl() !== el)
                    el.removeAttribute("tabindex");
            }, {once:true});
        }
        if (activeControl() !== el || el === marked) return;
        clear();
        const tree = el.getRootNode();
        if (style.getRootNode() !== tree) (tree.host ? tree : document.head).append(style);
        marked = el;
        marked.setAttribute("data-visus-consent-focus", "");
    }
    window.addEventListener("focusin", event => { if (marked && event.composedPath()[0] !== marked) clear(); }, true);
    window.addEventListener("focusout", () => {
        if (marked) requestAnimationFrame(() => { if (marked !== activeControl()) clear(); });
    }, true);
    window.addEventListener("keydown", event => {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return;
        const key = event.key;
        if (!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Enter"].includes(key)) return;
        const items = choices();
        if (!items.length) {
            // Autofocus can precede exposure (e.g. a fade or slide-in).
            // Until choices() finds a target, neither held nor fresh OK
            // may activate a recognized consent control.
            if (!catalog || key !== "Enter" || window.visusLoginActive?.()) return;
            const active = activeControl();
            if (active?.matches(controls) && inPrompt(active)) {
                event.preventDefault();
                event.stopImmediatePropagation();
            }
            return;
        }
        const active = activeControl();
        if (inPrompt(active) &&
                active.matches("textarea,select,input:not([type=checkbox],[type=radio],[type=button],[type=submit])")) return;
        const here = items.find(item => !item.pane && item.el === active);
        // Only a fresh OK on a focused control can activate it. Keep native
        // Enter for links and buttons. A first OK outside just enters the banner.
        const activate = here && key === "Enter" && event.isTrusted && !event.repeat;
        if (activate && active.matches('button,a[href],input[type=button],input[type=submit]')) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        if (activate) return active.click();
        if (!here) {
            if (!event.repeat) highlight(items.find(item => !item.pane) || items[0]);
            return;
        }
        if (key === "Enter") return;
        const horizontal = key === "ArrowLeft" || key === "ArrowRight";
        const sign = key === "ArrowLeft" || key === "ArrowUp" ? -1 : 1;
        let next = here, best = Infinity;
        for (const item of items) {
            if (horizontal && item.pane) continue;
            const dx = item.x - here.x, dy = item.y - here.y;
            const forward = sign * (horizontal ? dx : dy);
            const aligned = horizontal
                ? item.r.top < here.r.bottom && item.r.bottom > here.r.top
                : item.r.left < here.r.right && item.r.right > here.r.left;
            const score = forward + 3 * Math.abs(horizontal ? dy : dx) +
                (aligned ? 0 : 4 * (innerWidth + innerHeight));
            if (forward > 2 && score < best) { next = item; best = score; }
        }
        highlight(next);
    }, true);
})();
