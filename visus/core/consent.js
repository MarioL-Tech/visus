// Managed top-level pages only. Move focus among the provider's own
// consent controls. Never infer a preferred choice from labels or IDs.
(() => {
    if (window !== top) return;
    const containers = [
        "#onetrust-pc-sdk", "#onetrust-banner-sdk", "#sp-cc", "#consent-page",
        "#cookie-banner", "#cookie-consent", "#didomi-host", "#usercentrics-root",
        '[role=dialog][aria-label*="cookie" i]', '[role=dialog][id*="consent" i]',
        '[aria-modal=true][aria-labelledby*="cookie" i]', '[data-testid="cookie-banner"]'
    ].join(",");
    const controls = 'button,a[href],input:is([type=button],[type=submit],[type=checkbox],[type=radio]),' +
        '[role=button],[role=checkbox],[role=switch]';
    const visible = el => !el.closest('[inert],[hidden],[aria-hidden=true]') &&
        el.checkVisibility({opacityProperty:true, visibilityProperty:true});
    function choices(keyboard) {
        for (const root of document.querySelectorAll(containers)) {
            if (!visible(root)) continue;
            const items = [];
            for (const el of root.querySelectorAll(controls)) {
                if (!visible(el) || el.matches(':disabled,[aria-disabled=true]') || el.querySelector(controls)) continue;
                const r = el.getBoundingClientRect();
                const x = r.left + r.width / 2, y = r.top + r.height / 2;
                if (r.width < 3 || r.height < 3) continue;
                const hit = document.elementFromPoint(x, y);
                if (!hit || (!el.contains(hit) && hit !== keyboard)) continue;
                items.push({el, x, y, r});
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
    function highlight(el) {
        if (document.activeElement !== el) {
            const temporary = !el.hasAttribute("tabindex") && el.tabIndex < 0;
            if (temporary) el.tabIndex = -1;
            el.focus({preventScroll:true});
            if (temporary) el.addEventListener("blur", () => {
                if (el.getAttribute("tabindex") === "-1" && document.activeElement !== el)
                    el.removeAttribute("tabindex");
            }, {once:true});
        }
        if (document.activeElement !== el || el === marked) return;
        clear();
        if (!style.isConnected) document.head.append(style);
        marked = el;
        marked.setAttribute("data-visus-consent-focus", "");
    }
    window.addEventListener("focusin", event => { if (marked && event.target !== marked) clear(); }, true);
    window.addEventListener("focusout", () => {
        if (marked) requestAnimationFrame(() => { if (marked !== document.activeElement) clear(); });
    }, true);
    window.addEventListener("keydown", event => {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return;
        const key = event.key;
        if (!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Enter"].includes(key)) return;
        const items = choices();
        if (!items.length) return;
        const active = document.activeElement;
        if (active.closest(containers) && active.matches("textarea,select,input:not([type=checkbox],[type=radio],[type=button],[type=submit])")) return;
        const here = items.find(item => item.el === active);
        // Only a fresh OK on a focused control can activate it. Keep native
        // Enter for links and buttons. A first OK outside just enters the banner.
        const activate = here && key === "Enter" && event.isTrusted && !event.repeat;
        if (activate && active.matches('button,a[href],input[type=button],input[type=submit]')) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        if (activate) return active.click();
        if (!here) {
            if (!event.repeat) highlight(items[0].el);
            return;
        }
        if (key === "Enter") return;
        const horizontal = key === "ArrowLeft" || key === "ArrowRight";
        const sign = key === "ArrowLeft" || key === "ArrowUp" ? -1 : 1;
        let next = here, best = Infinity;
        for (const item of items) {
            const dx = item.x - here.x, dy = item.y - here.y;
            const forward = sign * (horizontal ? dx : dy);
            const aligned = horizontal
                ? item.r.top < here.r.bottom && item.r.bottom > here.r.top
                : item.r.left < here.r.right && item.r.right > here.r.left;
            const score = forward + 3 * Math.abs(horizontal ? dy : dx) +
                (aligned ? 0 : 4 * (innerWidth + innerHeight));
            if (forward > 2 && score < best) { next = item; best = score; }
        }
        highlight(next.el);
    }, true);
})();
