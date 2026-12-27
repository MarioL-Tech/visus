// Runs in an isolated browser world, only in the main frame.
(() => {
    if (window !== top) return;
    const streaming = ["https://www.netflix.com", "https://www.primevideo.com",
        "https://www.disneyplus.com", "https://www.joyn.at"].includes(location.origin);
    const catalog = streaming || location.origin === "https://open.spotify.com";
    const netflix = location.origin === "https://www.netflix.com";
    const prime = location.origin === "https://www.primevideo.com";
    const primeRow = '[data-testid="navigation-carousel-wrapper"]';
    const primeList = '[data-testid="card-container-list"]';
    const disney = location.origin === "https://www.disneyplus.com";
    const disneyRow = '[data-testid="slider-container"]';
    const disneyTile = disneyRow + ' [data-testid^="collection-tile-"]';
    const joyn = location.origin === "https://www.joyn.at";
    const joynRow = 'section:is([data-testid="LL"],[data-testid="LS"],[data-testid="LT10"])';
    const joynSearch = '[data-testid="SRCHPM"]';
    const dialogs = "dialog[open],[aria-modal=true]";
    const controls = [
        "a[href]", "button", "input", "select", "textarea", "[contenteditable=true]",
        "[role=button]", "[role=link]", "[role=tab]", "[role=menuitem]",
        "[role=checkbox]", "[role=option]", "[role=slider]", "[tabindex]"
    ].join(",");
    const ring = document.createElement("div");
    ring.setAttribute("aria-hidden", "true");
    ring.style.cssText = "position:fixed;pointer-events:none;z-index:2147483647;" +
        "outline:5px solid #9de4ff;box-shadow:0 0 0 8px #06192d;border-radius:8px";
    let target;
    function draw() {
        if (!target || target !== document.activeElement || !target.isConnected) {
            clear();
            return;
        }
        if (streaming && target !== watched) watchPoster(target);
        const poster = streaming && target.matches(posterSelector) ? tile(target) : target;
        // The fixed ring is not clipped by the provider's scrollport.
        // Hide it, but keep the selection so OK can reveal it safely.
        if (streaming && target.matches("a[href]") && (!available(target) || !hit(target, bounds(target)))) {
            ring.remove();
            return;
        }
        // Unentitled can mean sign-in, trial or a separate payment.
        // Never infer that an unmarked title is included.
        if (prime) ring.style.outlineColor = poster.matches('[data-card-entitlement="Unentitled"]')
            ? "#ffc361" : "#9de4ff";
        const rect = poster.getBoundingClientRect();
        const parent = document.fullscreenElement || document.documentElement;
        if (ring.parentNode !== parent) parent.append(ring);
        Object.assign(ring.style, {
            left: rect.left + "px", top: rect.top + "px",
            width: rect.width + "px", height: rect.height + "px"
        });
    }
    function ringAligned(el) {
        if (!ring.checkVisibility({opacityProperty: true, visibilityProperty: true})) return false;
        const shown = ring.getBoundingClientRect();
        const card = tile(el).getBoundingClientRect();
        // A transformed tile can have finer coordinates than the fixed ring.
        return ["left", "top", "right", "bottom"].every(edge => Math.abs(shown[edge] - card[edge]) < .5);
    }
    function clear() {
        shelfChanges.disconnect();
        watched = target = null;
        ring.remove();
    }
    function available(el) {
        return !el.matches(":disabled,[aria-disabled=true]") &&
            !el.closest("[inert],[aria-hidden=true]") &&
            el.checkVisibility({opacityProperty: true, visibilityProperty: true});
    }

    // A provider may remove a details panel without returning focus to
    // its opener. Never override an explicit destination chosen by the site.
    if (streaming) window.addEventListener("focusin", event => {
        const dialog = event.target.closest?.(dialogs);
        const opener = event.relatedTarget;
        if (!dialog || !opener?.matches(controls) || dialog.contains(opener)) return;
        // Focusing the dialog clears the watched poster. Keep its original
        // destination, not a recycled link at the same DOM position.
        const poster = opener === watched ? {href: destination, entry: shelfEntry} : null;
        const observer = new MutationObserver(() => {
            if (dialog.isConnected && dialog.matches(dialogs) && available(dialog)) return;
            observer.disconnect();
            requestAnimationFrame(() => {
                // Chromium can keep focus on a newly hidden child until
                // the next layout. A visible replacement always wins.
                const active = document.activeElement;
                if (active !== document.body && !(dialog.contains(active) && !available(active))) return;
                const modal = modalOpen();
                if ((modal && !modal.contains(opener)) || !opener.isConnected || !available(opener)) return;
                if (poster) {
                    if (opener.href !== poster.href || !opener.matches(posterSelector) ||
                            window.navigation?.currentEntry !== poster.entry || document.fullscreenElement ||
                            playerActive() || window.visusConsentPending?.() || window.visusLoginActive?.()) return;
                    // A panel may reset its shelf. Reveal and hit-test the
                    // original link instead of focusing it outside the row.
                    selectCard(opener, opener === selected ? column : undefined);
                    return;
                }
                opener.focus({preventScroll: true});
                if (document.activeElement === opener) {
                    target = opener;
                    draw();
                }
            });
        });
        // Watch only the chain that can hide or detach this dialog, not
        // every animation and metadata update on the provider's page.
        for (let node = dialog; node; node = node.parentElement) {
            observer.observe(node, {childList: true, attributes: true,
                attributeFilter: ["hidden", "aria-hidden", "aria-modal", "open", "class", "style"]});
        }
    }, true);

    // A row's next card can be outside the visible part of its scrollport.
    // Only move real scroll containers, never a provider's transformed slider.
    function scrollRow(current, root) {
        if (!root) return null;
        for (let row = current.parentElement; row && row !== document.body && root.contains(row); row = row.parentElement) {
            if (row.scrollWidth > row.clientWidth && ["auto", "scroll"].includes(getComputedStyle(row).overflowX)) return row;
        }
        return null;
    }
    function moveAlongRow(current, origin, sign, row, allowed) {
        const options = [];
        for (const el of row.querySelectorAll(controls)) {
            if (allowed && !allowed.has(el)) continue;
            if (el.contains(current) || current.contains(el) || !available(el)) continue;
            const r = el.getBoundingClientRect();
            if (r.width < 3 || r.height < 3 || r.bottom <= origin.top || r.top >= origin.bottom) continue;
            const distance = sign * (r.left + r.width / 2 - origin.left - origin.width / 2);
            if (distance > 2) options.push({el, distance});
        }
        const start = row.scrollLeft;
        // Bound synchronous scroll/layout attempts on long or virtualized rows.
        for (const {el} of options.sort((a, b) => a.distance - b.distance).slice(0, 4)) {
            el.scrollIntoView({block: "nearest", inline: "nearest", behavior: "instant", container: "nearest"});
            const r = el.getBoundingClientRect();
            if (el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2))) {
                el.focus({preventScroll: true});
                if (document.activeElement === el) return true;
            }
            row.scrollTo({left: start, behavior: "instant"});
        }
        return false;
    }
    function hit(el, rect) {
        const top = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
        if (el.contains(top)) return true;
        // Prime places a preview button over the native detail link.
        // Only accept that same card's overlay, never a dialog or CTA.
        return prime && el.matches(posterSelector) && el.closest(primeList) &&
            top?.closest('button[aria-expanded="false"],button[data-testid="poster-focus-button"]') &&
            tile(top) === tile(el);
    }

    // Restrict recognized catalog grids, not account forms, consent or
    // playback dialogs. Keep one destination per poster.
    const paths = {
        "www.netflix.com": ["/title/", "/watch/"],
        "www.primevideo.com": ["/detail/", "/gp/video/detail/"],
        "www.disneyplus.com": ["/browse/entity-"],
        "www.joyn.at": ["/play/serien/", "/play/filme/", "/play/live-tv/"]
    };
    const posterLinks = (paths[location.hostname] || []).flatMap(path =>
        [`a[href^="${path}"]`, `a[href^="${location.origin}${path}"]`]);
    posterLinks.push('a[data-testid="poster-link"]');
    // Disney also uses /browse/page- links outside brand shelves. Don't
    // turn unrelated navigation links into poster stops.
    if (disney) {
        const locale = location.pathname.match(/^\/[a-z]{2}-[a-z]{2}(?=\/|$)/i)?.[0];
        for (const prefix of locale ? ["", locale] : [""]) {
            posterLinks.push(disneyTile + ` a[href^="${prefix}/browse/page-"]`);
            if (prefix) posterLinks.push(`a[href^="${prefix}/browse/entity-"]`);
        }
    }
    // Joyn's channel menu also uses channel_id. Only count actual lane
    // cards, not the header flyout, genre links or hero controls.
    if (joyn) posterLinks.push(
        joynRow + ' a[data-testid="LLP"][href^="/play/live-tv?channel_id="]',
        joynRow + ' a:is([data-testid="CSP"],[data-testid="LL--series"],[data-testid="LL--movie"])' +
            ':is([href^="/serien/"],[href^="/filme/"])',
        joynSearch + ' a:is([data-testid^="SRCHCRESSTD-"],[data-testid="CSP"])' +
            ':is([href^="/serien/"],[href^="/filme/"])'
    );
    const posterSelector = posterLinks.join(",");
    const wrapper = '[data-testid="card"],[data-testid="super-carousel-card"],.title-card' +
        (disney ? "," + disneyTile : "") + (joyn ? "," + joynSearch + ' [data-testid="CS"]' : "");
    const tile = el => el.closest(wrapper) || el;
    // Joyn's search link can be 0×0 with a positioned child covering the
    // poster. Measure the card, but hit-test and focus the real link.
    const bounds = el => (joyn && el.matches('a[data-testid^="SRCHCRESSTD-"]') &&
        el.closest(joynSearch) ? tile(el) : el).getBoundingClientRect();
    // Count columns on the visible page, not all off-screen copies.
    function onPage(el) {
        const viewport = joyn ? scrollRow(el, el.closest(joynRow + "," + joynSearch)) : disney ? el.closest(disneyRow) :
            prime ? el.closest(primeList) : el.closest(".slider .sliderContent")?.parentElement;
        if (!viewport) return true;
        const frame = viewport.getBoundingClientRect();
        const r = tile(el).getBoundingClientRect();
        const x = r.left + r.width / 2;
        return x >= Math.max(0, frame.left) && x < Math.min(innerWidth, frame.right);
    }
    function catalogTargets() {
        const titles = document.querySelectorAll(posterSelector);
        // A single Joyn search result still needs its wrapper for focus.
        const minimum = joyn && document.querySelector(joynSearch) ? 1 : 2;
        if (titles.length < minimum) return null;
        const targets = new Set(), posters = new Set();
        for (const title of titles) {
            const poster = tile(title);
            if (posters.has(poster) || !available(title) || !title.getClientRects().length) continue;
            if (netflix && !onPage(title)) continue;
            posters.add(poster);
            targets.add(title);
        }
        if (targets.size < minimum) return null;
        const cards = [...targets];
        for (const el of document.querySelectorAll([
            'input', 'select', 'textarea', 'a[href="/"]', 'a[href="/browse"]',
            'a[href*="/search"]', 'a[href="/suche"]', 'a[href*="/login"]', 'a[href*="/auth-redirect"]',
            'a[href="/play/live-tv"]', '[data-testid="LRA"]', '[data-testid="LLA"]',
            'button[aria-label*="search" i]', 'button[aria-label*="suche" i]',
            '[data-uia="play-button"]', '[data-testid="play-button"]', '[data-testid="playback-action"]',
            'button[aria-label^="Play" i]', 'button[aria-label^="Abspielen" i]',
            '[role=dialog] button', 'form button', '[id*="cookie" i] button', '#onetrust-banner-sdk button'
        ].join(","))) {
            if (!posters.has(el.closest(wrapper)))
                targets.add(el);
        }
        return {targets, cards};
    }

    // A row is made of whole posters, not the differently sized links
    // inside them. Keep the requested column across short intermediate rows.
    function tvStep(items, focused, key, column, tile) {
        const boxes = items.map(el => ({el, r: tile(el).getBoundingClientRect()}))
            .filter(({r}) => r.width > 0 && r.height > 0)
            .sort((a, b) => a.r.top - b.r.top || a.r.left - b.r.left);
        const rows = [];
        for (const box of boxes) {
            const first = rows.at(-1)?.[0].r;
            if (!first || box.r.top - first.top >= Math.min(first.height, box.r.height) * .5)
                rows.push([]);
            rows.at(-1).push(box);
        }
        for (const row of rows) row.sort((a, b) => a.r.left - b.r.left);
        const y = rows.findIndex(row => row.some(box => box.el === focused));
        if (y < 0) return {el: rows[0]?.[0].el, column: 0};
        const x = rows[y].findIndex(box => box.el === focused);
        if (key === "ArrowLeft" || key === "ArrowRight") {
            const next = x + (key === "ArrowLeft" ? -1 : 1);
            return {el: rows[y][next]?.el, column: next, sidebar: next < 0};
        }
        const next = rows[y + (key === "ArrowUp" ? -1 : 1)];
        const preferred = column ?? x;
        return {el: next?.[Math.min(preferred, next.length - 1)].el, column: preferred};
    }

    function pinned(el) {
        for (let node = el; node && node !== document.body; node = node.parentElement) {
            const position = getComputedStyle(node).position;
            if (position === "fixed" || position === "sticky") return node;
        }
        return null;
    }

    // Reveal a candidate only along the vertical axis. A horizontal carousel
    // must keep its position when moving to the row above or below it.
    function focusVertical(el) {
        const moved = [];
        for (let box = el.parentElement; box; box = box.parentElement) {
            const page = box === document.scrollingElement;
            if (box.scrollHeight <= box.clientHeight ||
                    (!page && !["auto", "scroll"].includes(getComputedStyle(box).overflowY))) continue;
            let top = page ? 0 : box.getBoundingClientRect().top + box.clientTop;
            const bottom = top + (page ? innerHeight : box.clientHeight);
            const r = bounds(el);
            // A sticky header can hide the title even when the center hits.
            // Center posters in the space below it if the whole link fits.
            if (streaming && el.matches(posterSelector)) {
                const header = pinned(document.elementFromPoint(r.left + r.width / 2, top + 1));
                if (header && box.contains(header) && !header.contains(el)) {
                    const edge = header.getBoundingClientRect().bottom;
                    if (bottom - edge >= r.height) top = edge;
                }
            }
            if (r.top >= top && r.bottom <= bottom && hit(el, r)) continue;
            moved.push([box, box.scrollTop]);
            box.scrollTo({top: box.scrollTop + r.top + r.height / 2 - (top + bottom) / 2, behavior: "instant"});
        }
        if (hit(el, bounds(el))) {
            el.focus({preventScroll: true});
            if (document.activeElement === el) return true;
        }
        // A covered or non-focusable item must not leave the page displaced.
        for (const [box, top] of moved.reverse()) box.scrollTo({top, behavior: "instant"});
        return false;
    }
    let selected, column, railReturn;
    const [sliderSelector, nextArrow, prevArrow] = joyn
        ? [joynRow, 'button[data-testid="LRA"]', 'button[data-testid="LLA"]']
        : prime ? [primeRow, 'button[data-testid="right-arrow"]', 'button[data-testid="left-arrow"]']
        : netflix ? [".slider", ".handleNext", ".handlePrev"] : [];
    const handle = nextArrow + "," + prevArrow;
    function pageCards(slider) {
        return [...slider.querySelectorAll(posterSelector)].filter(el =>
            available(el) && onPage(el) && hit(el, el.getBoundingClientRect()))
            .sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
    }
    let pageTimer;
    function followPage(button) {
        const slider = button.closest(sliderSelector);
        const forward = button.matches(nextArrow);
        const before = pageCards(slider).map(el => el.href).join("\n");
        let lastScroll;
        let attempts = 10;
        function settle() {
            if (!slider.isConnected || (document.activeElement !== button && document.activeElement !== document.body) ||
                    modalOpen() || playerActive() || document.fullscreenElement || window.visusConsentPending?.()) return;
            const cards = pageCards(slider);
            const strip = joyn ? (cards.length && scrollRow(cards[0], slider)) :
                slider.querySelector(prime ? primeList : ".sliderContent");
            const moving = prime || joyn ? strip?.scrollLeft !== lastScroll :
                strip?.getAnimations().some(a => a.playState === "running");
            lastScroll = strip?.scrollLeft;
            if (!moving && cards.length && cards.map(el => el.href).join("\n") !== before) {
                const index = forward ? 0 : cards.length - 1;
                selectCard(cards[index], index);
            } else if (--attempts) pageTimer = setTimeout(settle, 100);
        }
        pageTimer = setTimeout(settle, 100);
    }
    function selectCard(el, preferred) {
        const row = scrollRow(el, document);
        const start = row?.scrollLeft;
        if (row) {
            const box = row.getBoundingClientRect(), r = bounds(el);
            const delta = r.left < box.left ? r.left - box.left : Math.max(0, r.right - box.right);
            if (delta) row.scrollBy({left: delta, behavior: "instant"});
        }
        if (!focusVertical(el)) {
            row?.scrollTo({left: start, behavior: "instant"});
            return false;
        }
        selected = target = el;
        column = preferred;
        draw();
        return true;
    }

    // The ring is fixed to the screen. Inserting a shelf can move the
    // focused poster without firing a scroll, resize or focus event.
    let watched, destination, shelfEntry;
    function watchPoster(el) {
        shelfChanges.disconnect();
        watched = null;
        if (!el.matches(posterSelector) || el.closest(dialogs)) return;
        watched = el;
        destination = el.href;
        shelfEntry = window.navigation?.currentEntry;
        // Only watch direct changes along this card's path, not the
        // whole catalog, previews or our ring on the document element.
        // Prime can change the cue without replacing or moving the link.
        // Register each node once: a second observe would replace its options.
        const cueTile = prime ? tile(el) : null;
        for (let node = el; node && node !== document.documentElement; node = node.parentElement) {
            if (node === cueTile) {
                shelfChanges.observe(node, {childList: node !== el, attributeFilter: ["data-card-entitlement"]});
            } else if (node !== el) {
                shelfChanges.observe(node, {childList:true});
            }
        }
    }
    const shelfChanges = new MutationObserver(records => {
        if (!watched || watched !== target) return;
        const blocked = () => document.fullscreenElement || modalOpen() || playerActive() ||
            window.visusConsentPending?.() || window.visusLoginActive?.();
        if (watched === document.activeElement) {
            // Only reveal a previously visible card displaced by an
            // insertion above it, not one hidden by a manual scroll.
            if (ring.isConnected && records.some(r => [...r.addedNodes].some(n =>
                    n.compareDocumentPosition(watched) & Node.DOCUMENT_POSITION_FOLLOWING)) &&
                    available(watched) && !hit(watched, bounds(watched)) && !blocked())
                selectCard(watched, column);
            draw();
            return;
        }
        // Never take focus from a provider-selected control or a prompt.
        const old = watched, href = destination;
        clear();
        if (document.activeElement !== document.body || shelfEntry !== window.navigation?.currentEntry || blocked()) return;
        const removed = records.find(r => [...r.removedNodes].some(n => n.contains(old)));
        if (!removed) return;
        const added = records.filter(r => r.target === removed.target).flatMap(r => [...r.addedNodes]);
        const cards = catalogTargets()?.cards.filter(el => added.some(n => n.contains(el)));
        if (!cards?.length) return;
        const same = cards.filter(el => el.href === href);
        if (same.length === 1) {
            selectCard(same[0]);
            return;
        }
        // A whole new section at the same slot has no matching title.
        // Keep the column, but don't treat its new link as confirmed.
        const row = removed.removedNodes[0];
        if (same.length || removed.removedNodes.length !== 1 || !row.matches?.("section") ||
                removed.addedNodes.length !== 1 || !removed.addedNodes[0].matches?.("section") ||
                added.length !== 1) return;
        const index = [...row.querySelectorAll(posterSelector)].indexOf(old);
        if (index >= 0 && selectCard(cards[Math.min(index, cards.length - 1)])) destination = null;
    });

    // Use the site's visible navigation. Keep the last poster while
    // exploring a left-hand menu, without activating any of its links.
    function moveShelf({cards, targets}, current, key) {
        const horizontal = key === "ArrowRight" || key === "ArrowLeft";
        // A wide search box otherwise drops into the middle of the row.
        if (key === "ArrowDown" && window.visusCatalogSearch?.(current)) {
            const bottom = current.getBoundingClientRect().bottom;
            let first;
            for (const el of cards) {
                const r = bounds(el);
                // Joyn scrolls the top of the poster under its sticky input.
                const y = joyn ? r.top + r.height / 2 : r.top;
                if (y < bottom || !onPage(el)) continue;
                if (hit(el, r)) return selectCard(el, 0);
                first ??= el;
            }
            // Results may arrive entirely below the fold. Only on Down,
            // try revealing the first card and recheck the native link hit.
            if (first) return selectCard(first, 0);
        }
        const row = sliderSelector && current.closest(sliderSelector);
        if ((prime || joyn) && row && horizontal && current.matches(handle)) {
            const right = current.matches(nextArrow);
            if (right === (key === "ArrowRight")) return true;
            const visible = pageCards(row);
            const edge = right ? visible.at(-1) : visible[0];
            return edge && selectCard(edge, undefined);
        }
        const menu = current.closest("nav,[role=navigation]");
        if (menu && railReturn && cards.includes(railReturn) && targets.has(current) &&
                current.getBoundingClientRect().right <= railReturn.getBoundingClientRect().left) {
            if (key === "ArrowRight") return selectCard(railReturn, column);
            if (key === "ArrowLeft") return true;
            const links = [...targets].filter(el => menu.contains(el) && el.matches("a,button") &&
                available(el) && hit(el, el.getBoundingClientRect()))
                .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
            const index = links.indexOf(current);
            if (index < 0) return false;
            const next = links[index + (key === "ArrowUp" ? -1 : 1)];
            if (next && focusVertical(next)) {
                target = next;
                draw();
            }
            return true;
        }
        if (!cards.includes(current) || !hit(current, bounds(current))) return false;
        railReturn = null;
        // Left/Right can scroll a shelf, changing which column
        // the poster occupies. Recompute that column on the next Up/Down.
        const items = (prime || disney || joyn) && !horizontal ? cards.filter(onPage) : cards;
        const step = tvStep(items, current, key, current === selected ? column : undefined, tile);
        const scrolling = ((prime || joyn) && row) || (disney && current.closest(disneyRow));
        if (step.el) return selectCard(step.el, scrolling && horizontal ? undefined : step.column);
        if (joyn && key === "ArrowUp" && current.closest(joynSearch)) {
            const query = [...targets].find(el => window.visusCatalogSearch?.(el));
            if (query && focusVertical(query)) {
                target = query;
                draw();
                return true;
            }
        }
        if (row && horizontal) {
            const button = row.querySelector(key === "ArrowRight" ? nextArrow : prevArrow);
            if (button && button.dataset.disabled !== "true" && available(button) &&
                    hit(button, button.getBoundingClientRect()) && focusVertical(button)) {
                target = button;
                draw();
                return true;
            }
        }
        if (!step.sidebar) return false;
        const left = current.getBoundingClientRect().left;
        const entry = [...targets].find(el => !cards.includes(el) && el.closest("nav,[role=navigation]") &&
            el.matches("a,button") && available(el) && el.getBoundingClientRect().right <= left &&
            hit(el, el.getBoundingClientRect()));
        if (!entry || !focusVertical(entry)) return false;
        railReturn = current;
        if (current !== selected) column = undefined;
        target = entry;
        draw();
        return true;
    }

    // Shelves can remount in a different order. Never use a title's
    // ordinal among duplicate URLs as its identity on Back.
    // An empty list can still load; null means we can't tell copies apart.
    function returnMatches(cards, href, shelf) {
        if (shelf && document.querySelectorAll("section#" + CSS.escape(shelf)).length > 1)
            return null;
        const matches = cards.filter(el => el.href === href &&
            (!shelf || el.closest("section")?.id === shelf));
        return matches.length > 1 ? null : matches;
    }

    // Only undo a same-document push immediately following OK on a poster.
    let opening, restoreTimer;
    const trail = [];
    function cancelRestore() { clearTimeout(pageTimer); clearTimeout(restoreTimer); restoreTimer = null; }
    if (streaming) window.navigation?.addEventListener("currententrychange", event => {
        cancelRestore();
        railReturn = selected = null;
        const key = navigation.currentEntry.key;
        if (event.navigationType === "push" && opening?.key === event.from.key &&
                performance.now() < opening.until) {
            trail.push({...opening, destination: key});
            if (trail.length > 12) trail.shift();
        } else if (event.navigationType === "traverse" && trail.at(-1)?.key === key &&
                trail.at(-1).destination === event.from.key) {
            const saved = trail.pop();
            let attempts = 30;
            function restore() {
                restoreTimer = null;
                if (document.activeElement !== document.body || document.fullscreenElement ||
                        modalOpen() || playerActive()) return;
                const matches = returnMatches(catalogTargets()?.cards ?? [], saved.href, saved.shelf);
                if (!matches || (matches.length && selectCard(matches[0], saved.column))) return;
                if (--attempts) restoreTimer = setTimeout(restore, 80);
            }
            if (saved.href) restoreTimer = setTimeout(restore, 50);
        } else if (event.navigationType !== "replace") trail.length = 0;
        opening = null;
    });
    window.addEventListener("pointerdown", () => {
        cancelRestore();
        opening = selected = railReturn = null;
        clear();
    }, true);
    // A client-side route change can remove the focused card without
    // focusing another control. Don't leave a ring on unrelated content.
    window.addEventListener("focusout", () => requestAnimationFrame(draw), true);
    window.addEventListener("focusin", draw, true);
    window.addEventListener("scroll", draw, true);
    window.addEventListener("resize", draw);
    function modalOpen() {
        return [...document.querySelectorAll(dialogs)].find(el => available(el) && el.getClientRects().length);
    }
    function playerActive() {
        // Don't turn playback seeking into navigation.
        return [...document.querySelectorAll("video")].some(video => {
            if (video.paused && !(streaming && (video.controls || document.fullscreenElement))) return false;
            if (catalog && !document.fullscreenElement && !video.controls && video.muted &&
                    (video.closest('[aria-hidden=true]') || getComputedStyle(video).pointerEvents === "none")) return false;
            const r = video.getBoundingClientRect();
            return video.checkVisibility({opacityProperty: true, visibilityProperty: true}) &&
                Math.min(r.right, innerWidth) - Math.max(0, r.left) >= innerWidth * .75 &&
                Math.min(r.bottom, innerHeight) - Math.max(0, r.top) >= innerHeight * .6;
        });
    }
    // A catalog can remove the poster and focus Retry or a different
    // title before OK is released. Remember only where this Enter
    // sequence began. A fresh keydown never inherits the previous press.
    let posterPress = false;
    window.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.repeat) posterPress = false;
        if (window.visusLoginActive?.()) return;
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return;
        const key = event.key;
        const current = document.activeElement;
        // Joyn can open a nested shadow dialog after results arrive.
        // Leave its native focus trap in charge, not the catalog below.
        if (joyn && current?.matches("cmp-banner")) return;
        if (streaming) {
            if (key === "Enter" && (posterPress || (watched && current === watched)) &&
                    !document.fullscreenElement && !playerActive()) {
                const modal = modalOpen();
                // A details dialog can autofocus a button during poster OK.
                // A press that starts inside the dialog is still native.
                if (!event.repeat) posterPress = !modal;
                else if (posterPress && (!modal ||
                        (modal.contains(current) && current.matches("button") && !current.form))) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    return;
                }
            }
            // Virtualized shelves can reuse the focused anchor for a different
            // title. Compare at keydown, even before a mutation callback runs.
            if (key === "Enter" && watched && current === watched && current.href !== destination &&
                    !document.fullscreenElement && !playerActive() && !modalOpen()) {
                event.preventDefault();
                event.stopImmediatePropagation();
                if (!event.repeat && current.matches(posterSelector) && available(current) &&
                        selectCard(current)) destination = current.href;
                return;
            }
            // After a wheel scroll or layout change, Enter would follow the
            // hidden link. Reveal it first and require a fresh press.
            if (key === "Enter" && current === target && current?.matches("a[href]") &&
                    !document.fullscreenElement && !playerActive()) {
                const modal = modalOpen();
                if (!modal?.contains(current) &&
                        (modal || event.repeat || !available(current) || !hit(current, bounds(current)))) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    if (!modal && !event.repeat && available(current))
                        selectCard(current, current === selected ? column : undefined);
                    return;
                }
                // A spacer can move a visible poster without any watched
                // mutation or scroll. Show the real target before accepting OK.
                if (!modal && current === watched && !ringAligned(current)) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    opening = null;
                    draw();
                    return;
                }
            }
            // A held Back can repeat while the provider rebuilds the shelf.
            if (restoreTimer && key === "Escape" && event.repeat && current === document.body &&
                    !modalOpen() && !document.fullscreenElement && !playerActive()) {
                event.preventDefault();
                event.stopImmediatePropagation();
                return;
            }
            const sliderOK = sliderSelector && key === "Enter" && current === target && current?.closest(sliderSelector) &&
                !modalOpen() && !document.fullscreenElement && !playerActive();
            const paging = sliderOK && current.matches(handle);
            // A held OK must not page twice or start the newly focused film.
            if (event.repeat && sliderOK && (paging || current.matches(posterSelector))) {
                event.preventDefault();
                event.stopImmediatePropagation();
                return;
            }
            cancelRestore();
            if (!event.repeat) opening = null;
            if (paging) followPage(current);
            if (key === "Enter" && !event.repeat && current?.matches(posterSelector) &&
                    !modalOpen() && !document.fullscreenElement && !playerActive()) {
                const cards = catalogTargets()?.cards;
                if (cards?.includes(current)) {
                    const shelf = current.closest("section")?.id;
                    // Still handle Back when the original occurrence was ambiguous.
                    const href = returnMatches(cards, current.href, shelf) ? current.href : null;
                    opening = {key: window.navigation?.currentEntry.key, href, shelf,
                        column: selected === current ? column : undefined, until: performance.now() + 1500};
                }
            }
            const previous = trail.at(-1);
            if (key === "Escape" && previous && navigation.currentEntry.key === previous.destination &&
                    navigation.entries()[navigation.currentEntry.index - 1]?.key === previous.key &&
                    !document.fullscreenElement && !playerActive() && !current.isContentEditable &&
                    !current.matches("input,textarea,select") && !modalOpen()) {
                event.preventDefault();
                event.stopImmediatePropagation();
                if (!event.repeat) history.back();
                return;
            }
        }
        if (key === "Enter" && target && target === current &&
                !current.matches("button,input,textarea,select,a[href],[contenteditable=true]")) {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (!event.repeat) current.click();
            return;
        }
        if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(key)) return;
        const horizontal = key === "ArrowLeft" || key === "ArrowRight";
        const sign = key === "ArrowLeft" || key === "ArrowUp" ? -1 : 1;
        if (!current || current.isContentEditable || current.matches("textarea") ||
                (streaming && horizontal && current.matches('input[type=password],input[inputmode=numeric],input[autocomplete=one-time-code]')) ||
                (!horizontal && current.matches("select")) ||
                (horizontal && (current.matches("input[type=range],[role=slider]") ||
                    (current.matches("input") && current.value)))) return;
        if (playerActive()) return;

        const vertical = catalog && !horizontal;
        if (vertical && current.matches('[aria-expanded=true]') &&
                window.visusCatalogSearch?.(current)) return;
        let origin = current.matches(controls) ? bounds(current) : null;
        const candidates = [];
        const modal = current.closest(dialogs) || modalOpen();
        const root = modal || document.fullscreenElement || document;
        // Some providers show a modal without moving keyboard focus.
        // Don't rank its buttons relative to the old background poster.
        if (streaming && modal && !modal.contains(current)) origin = null;
        // The isolated Spotify adapter owns its rows and sidebar. The
        // geometric fallback remains available for consent and forms.
        if (!modal && !document.fullscreenElement && window.visusMusicMove?.(current, key, tvStep)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            clear();
            return;
        }
        const grid = streaming && !modal && !document.fullscreenElement && catalogTargets();
        if (grid && moveShelf(grid, current, key)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            return;
        }
        // At the end of a poster row, only expose its carousel arrows.
        // moveShelf already handles the provider's sidebar.
        const profiles = netflix && horizontal && !modal && !document.fullscreenElement &&
            current.matches(".profile-link") && current.closest(".profiles-gate-container");
        const allowed = profiles ? new Set(profiles.querySelectorAll(".profile-link"))
            : horizontal && grid && grid.cards.includes(current)
            ? new Set([...grid.targets].filter(el => el.matches('[data-testid="LRA"],[data-testid="LLA"]')))
            : grid?.targets || (!modal && !document.fullscreenElement && window.visusMusicConsent?.());
        // After pointer scrolling or a site redraw, recover from what is
        // visible, not the coordinates of a stale off-screen selection.
        const recover = vertical && origin && (!root.contains(current) || !hit(current, origin) ||
            (!modal && sign < 0 && scrollY > 0 && pinned(current)));
        if (recover) origin = null;
        const preferRows = vertical && !modal && (recover || (origin && !pinned(current)));
        const row = catalog && horizontal && origin && scrollRow(current, root);
        if (row && moveAlongRow(current, origin, sign, row, allowed)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            target = document.activeElement;
            draw();
            return;
        }
        for (const el of root.querySelectorAll(controls)) {
            if (allowed && !allowed.has(el)) continue;
            if ((el === current && !recover) || el.matches(":disabled,[aria-disabled=true]") ||
                el.closest("[inert],[aria-hidden=true]")) continue;
            if (row && row.contains(el)) continue;
            const r = el.getBoundingClientRect();
            // At a row edge allow an adjacent carousel arrow but never
            // jump diagonally to a different lane or an unrelated action.
            if (catalog && horizontal && origin && !modal &&
                    (r.top >= origin.bottom || r.bottom <= origin.top)) continue;
            // Skip focusable list containers, not the cards inside them.
            if (r.width > innerWidth * .5 && el.querySelector(controls)) continue;
            if (el !== current && (el.contains(current) || (current !== document.body && current.contains(el)
                    && current.matches("a,button,[role=button]")))) continue;
            if (r.width < 3 || r.height < 3 || r.right <= 0 || r.left >= innerWidth ||
                (!vertical && (r.bottom <= 0 || r.top >= innerHeight))) continue;
            const x = (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2;
            const y = vertical ? r.top + r.height / 2 : (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2;
            let score = y * innerWidth + x;
            if (vertical && !origin && (y < 0 || y > innerHeight || !hit(el, r))) {
                if (sign * (y - innerHeight / 2) <= 0) continue;
                score = (innerHeight + Math.abs(y - innerHeight / 2)) * innerWidth + x;
            }
            if (origin && origin.width && origin.height) {
                const dx = x - origin.left - origin.width / 2;
                const dy = y - origin.top - origin.height / 2;
                const forward = sign * (horizontal ? dx : dy);
                if (forward < 2) continue;
                const offset = Math.abs(horizontal ? dy : dx);
                const gap = horizontal ? Math.max(origin.top - r.bottom, r.top - origin.bottom, 0)
                    : Math.max(origin.left - r.right, r.left - origin.right, 0);
                // A short track row may start far to the left of a wide
                // album tile. Don't skip it for a better-aligned later row.
                const lateral = offset * .65 + gap * 3;
                score = forward + (allowed && vertical ? Math.min(lateral, r.height / 2) : lateral);
            }
            // A fixed header is visually closer than the row hidden
            // underneath it. Prefer that row until we reach the top.
            if (preferRows && y >= 0 && y <= innerHeight && pinned(el))
                score += origin ? innerHeight : innerHeight * innerWidth;
            candidates.push({el, x, y, score});
        }
        let attempts = 0;
        for (const {el, x, y} of candidates.sort((a, b) => a.score - b.score)) {
            if (!available(el)) continue;
            if (vertical) {
                if (++attempts > 12) break;
                if (!focusVertical(el)) continue;
            } else {
                if (!el.contains(document.elementFromPoint(x, y))) continue;
                el.focus({preventScroll: true});
                if (document.activeElement !== el) continue;
                el.scrollIntoView({block: "nearest", inline: "nearest", behavior: "instant"});
            }
            event.preventDefault();
            event.stopImmediatePropagation();
            target = el;
            draw();
            return;
        }
        // Keep the browser from scrolling away from the focused card at
        // a vertical boundary. Horizontal sliders can handle their own edges.
        if (allowed || (vertical && (origin || recover || current === target))) {
            event.preventDefault();
            event.stopImmediatePropagation();
        }
        if (row) event.preventDefault();
    }, true);
})();
