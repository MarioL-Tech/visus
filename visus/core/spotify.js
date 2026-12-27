// A TV navigation rail around Spotify's own player. No account data, API,
// content mirroring or replacement playback. Leave consent and ads intact.
(() => {
    if (window !== top || location.origin !== "https://open.spotify.com") return;
    function install() {
        const panel = '[data-visus-playing]';
        // The title of a playing song often links to its parent album.
        const playing = 'a[href^="/track/"],a[href^="/episode/"],a[href^="/album/"]';
        const style = document.createElement("style");
        style.textContent = `
            #visus-music { position: fixed; inset: 0 auto 0 0; width: 23vw;
                z-index: 1000; display: flex; flex-direction: column; justify-content: center;
                gap: 1vh; padding: 3vw; box-sizing: border-box;
                background: linear-gradient(110deg,#08101b,#102636f7 70%,#102636ed);
                box-shadow: 3vw 0 6vw #020a1499;
                font: 600 clamp(16px,1.55vw,52px) system-ui; color: #e2f4ff;
                visibility: hidden; pointer-events: none; }
            #visus-music[data-open] { visibility: visible; pointer-events: auto; }
            #visus-music strong { margin: 0 1.3vw 3vh; letter-spacing: .22em; font-size: .82em; color: #9de4ff; }
            #visus-music button { background: transparent; color: inherit; border: 0; margin: 0;
                padding: 1.4vh 1.3vw; text-align: left; font: inherit; border-radius: .75vw; cursor: pointer; }
            #visus-music button[aria-current], #visus-music button:hover { color: #082136; background: #dff3ff; outline: none; }
            #visus-music button[hidden] { display: none !important; }
            html[data-visus-music] #main [data-visus-entry] {
                outline: 4px solid #83f7d1 !important; outline-offset: -4px !important;
                box-shadow: inset 0 0 0 6px #051a19, 0 0 0 2px #051a19 !important;
                background-color: #83f7d11f; border-radius: 10px; scroll-margin: 2vh 1vw;
            }
            #visus-music span { margin: 3vh 1.3vw 0; font-size: .72em; line-height: 1.65;
                white-space: pre-line; font-weight: 400; color: #c4deed; }
            html[data-visus-music] #main { --tv-scale: 1; zoom: var(--tv-scale);
                height: calc(100vh / var(--tv-scale)) !important; }
            /* Scale the provider's layout as a unit. Resizing individual
               artwork breaks Spotify's virtualized shelves and track rows. */
            @media (min-width: 1280px) { html[data-visus-music] #main { --tv-scale: 1.125; } }
            @media (min-width: 1750px) { html[data-visus-music] #main { --tv-scale: 1.5; } }
            @media (min-width: 2400px) { html[data-visus-music] #main { --tv-scale: 2; } }
            @media (min-width: 3500px) { html[data-visus-music] #main { --tv-scale: 3; } }
            html[data-visus-music] #main > [data-testid="root"] { height: 100% !important; }
            /* An expanded Library makes the main view inert. Only cap
               the docked column; never force a collapsed library open. */
            html[data-visus-music] #main #Desktop_LeftSidebar_Id:has(~ #main-view:not([inert])) {
                max-width: max(240px, calc(22vw / var(--tv-scale)));
            }
            html[data-visus-music] #main ${panel} {
                max-width: max(280px, calc(25vw / var(--tv-scale)));
            }
            @media (max-width: 1050px) { #visus-music span { display: none; } }
        `;
        document.head.append(style);
        const rail = document.createElement("div");
        rail.id = "visus-music";
        rail.setAttribute("role", "navigation");
        rail.setAttribute("aria-label", "Spotify TV");
        const mark = document.createElement("strong");
        mark.textContent = "VISUS";
        rail.append(mark);
        // Desktop uses a main landmark. The compact player instead
        // places several independent carousels directly under #main.
        const browse = '#main main, #main [role="main"], #main [data-testid="carousel-mwp"]';
        const libraryRow = '[role=group][aria-labelledby^="listrow-title-spotify:"]';
        const libraryAction = libraryRow + ' > [role=button][aria-labelledby^="listrow-title-spotify:"]';
        const actions = [
            ["Browse", browse, '[data-testid="card-click-handler"], a[href], button, [role=button][tabindex]'],
            ["Search", 'form[role="search"]', 'input'],
            ["Library", '#Desktop_LeftSidebar_Id, [data-testid="left-sidebar"], [data-testid="your-library-x"]',
                'a[href], button, [role="button"][tabindex], ' + libraryAction],
            ["Player", '[data-testid="now-playing-bar"]', 'button, a[href]'],
            ["Login", '#main', '[data-testid="login-button"],a[href*="accounts.spotify.com/login"]']
        ];
        const links = [];
        let current, highlight, selected, selectedResult, panelReturn;
        let column = 0;
        const cardGroup = '[data-testid="home-card"],[data-encore-id="card"]';
        const group = el => el.closest(cardGroup) || el.closest('[data-testid="card-click-handler"]');
        const tile = el => el.closest('[data-testid="tracklist-row"],' + libraryRow) || group(el) || el;
        function usable(control) {
            return !control.matches(":disabled,[aria-disabled=true],input[type=hidden]") &&
                !control.closest("[inert],[aria-hidden=true],[hidden]") &&
                control.checkVisibility({opacityProperty: true, visibilityProperty: true}) &&
                control.getClientRects().length > 0;
        }
        const music = ['track', 'album', 'playlist', 'artist', 'show', 'episode', 'collection', 'genre']
            .map(kind => 'a[href^="/' + kind + '/"]').join(",");
        const play = '[data-testid="play-button"],[data-testid="play-pause-button"]';
        const transport = ['control-button-skip-back', 'control-button-playpause', 'control-button-skip-forward']
            .map(id => '[data-testid="' + id + '"]').join(",");
        function sectionControls(link) {
            if (link.region === browse)
                return Array.from(document.querySelectorAll(`:is(${browse}) :is(${link.controls})`));
            return Array.from(document.querySelector(link.region)?.querySelectorAll(link.controls) ?? []);
        }
        function candidates(link) {
            const items = sectionControls(link).filter(usable);
            if (["visus-search", "visus-login"].includes(link.button.id)) return items.slice(0, 1);
            const player = link.button.id === "visus-player";
            const library = link.button.id === "visus-library";
            const tracks = new Map();
            const cards = new Map();
            for (const item of items) {
                const card = group(item);
                if (card && (item.matches('[data-testid="card-click-handler"][tabindex]') ||
                        (!cards.has(card) && item.matches(music)))) cards.set(card, item);
                const row = item.closest('[data-testid="tracklist-row"]');
                if (!row) continue;
                if (item.matches(play) || (!tracks.has(row) && item.matches('a[href^="/track/"]')))
                    tracks.set(row, item);
            }
            return items.filter(el => {
                if (player) return el.matches(transport);
                // In list mode the title is text. Only the full-row action
                // opens the item; artwork and trailing buttons are separate.
                if (library && el.closest(libraryRow)) return el.matches(libraryAction);
                // One stop per track/card, not artist, album and overflow
                // buttons on every row. Prefer an actual play action on tracks.
                const row = el.closest('[data-testid="tracklist-row"]');
                if (row) return tracks.get(row) === el;
                const card = group(el);
                if (card) return cards.get(card) === el;
                return el.matches(music + "," + play);
            });
        }
        function clearSelection() {
            panelReturn = null;
            selectedResult = null;
            highlight?.removeAttribute("data-visus-entry");
            highlight = selected = null;
        }
        function enter(control) {
            if (!usable(control)) return false;
            // Spotify's React grid redirects DOM focus to the row (and
            // sometimes the last poster). Keep a logical selection there;
            // OK still activates the original link. Text fields need focus.
            if (control.matches(libraryAction) || (group(control) && control.closest('[role="grid"]'))) {
                document.activeElement?.blur();
            } else {
                control.focus({preventScroll: true});
                if (document.activeElement !== control) return false;
            }
            rail.removeAttribute("data-open");
            clearSelection();
            selected = control;
            // A live result can keep its node and outline but change albums.
            // Bind only the selected main-pane link, not player controls.
            if (control.matches(music) && control.closest(browse))
                selectedResult = {href: control.href, stale: false};
            for (const link of links) {
                if (control.closest(link.region) && control.matches(link.controls)) {
                    link.last = control;
                    break;
                }
            }
            highlight = tile(control);
            highlight.setAttribute("data-visus-entry", "");
            highlight.scrollIntoView({block: "nearest", inline: "nearest", behavior: "instant"});
            return true;
        }
        // Spotify names its resizable CSS container panel-slot. The peek
        // wrapper and link destination vary between desktop layouts.
        function playingPanel() {
            const slots = document.querySelectorAll('#main #main-view ~ div div[style*="width:"]');
            for (const slot of slots) {
                if (!usable(slot) || slot.closest('[role=dialog],[aria-modal=true]') ||
                        slot.querySelector('[data-testid="tracklist-row"]')) continue;
                const named = getComputedStyle(slot).containerName === "panel-slot";
                if (!named && !slot.matches('#main-view + div [aria-hidden=false] > div')) continue;
                if (slot.querySelector(playing)) return slot;
            }
        }
        function dialogOpen() {
            return document.fullscreenElement ||
                [...document.querySelectorAll('dialog[open],[aria-modal=true],[role=dialog],[role=menu],[role=listbox]')]
                    .some(el => {
                        if (!usable(el)) return false;
                        // Spotify uses listbox for the inline search filters
                        // too. Keep suggestions and focused filters native.
                        const inlineFilters = /^\/search(?:\/|$)/.test(location.pathname) &&
                            el.matches('#main main [data-testid="carousel-scroller"] [role=listbox]') &&
                            el.querySelector(':scope > [role=option]');
                        return (!inlineFilters && !el.matches('#Desktop_LeftSidebar_Id [role=listbox]')) ||
                            el.matches('[popover],[aria-modal=true],:focus-within') ||
                            ['absolute', 'fixed'].includes(getComputedStyle(el).position);
                    });
        }
        window.visusMusicConsent = () => {
            const buttons = [...document.querySelectorAll('#onetrust-banner-sdk button')].filter(usable);
            return buttons.length ? new Set(buttons) : null;
        };
        function sidebar(link) {
            // A route may have rebuilt its cards before the debounced
            // availability scan has re-enabled the Browse shortcut.
            if (link?.button.hidden && candidates(link).length) link.button.hidden = false;
            const choice = link && !link.button.hidden ? link : links.find(item => !item.button.hidden);
            if (!choice) return false;
            clearSelection();
            for (const item of links) {
                if (item === choice) item.button.setAttribute("aria-current", "true");
                else item.button.removeAttribute("aria-current");
            }
            hint.textContent = choice.button.id === "visus-login"
                ? "OK   ·   Sign in with Chrome" + (candidates(choice).length ? "\n→   ·   Spotify email login" : "")
                : choice.button.id === "visus-search"
                    ? "OK on search field   ·   Keyboard\nDone, then ↓   ·   Results"
                    : "Menu   ·   Keyboard\nHome   ·   Keep playing";
            rail.setAttribute("data-open", "");
            choice.button.focus({preventScroll: true});
            return true;
        }
        function openSection(link) {
            const items = candidates(link);
            const player = items.find(el => el.matches('[data-testid="control-button-playpause"]'));
            if ((items.includes(link.last) && enter(link.last)) || (player && enter(player)) || items.some(enter)) {
                current = link;
                column = null;
            }
        }
        window.visusMusicMove = (focused, key, step) => {
            restoring = null;
            if (!rail.isConnected) return false;
            if (dialogOpen() || window.visusMusicConsent()) {
                rail.removeAttribute("data-open");
                return false;
            }
            const shortcut = links.find(link => link.button === focused);
            if (shortcut) {
                if (key === "ArrowRight") openSection(shortcut);
                if (key === "ArrowDown" || key === "ArrowUp") {
                    const shown = links.filter(link => !link.button.hidden);
                    sidebar(shown[shown.indexOf(shortcut) + (key === "ArrowUp" ? -1 : 1)] || shortcut);
                }
                return true;
            }
            if (panelReturn && focused === selected) {
                if (key === "ArrowRight") return true;
                if (panelReturn.isConnected && enter(panelReturn)) {
                    if (key === "ArrowLeft") return true;
                    focused = selected;
                } else return sidebar(current);
            }
            // Use the row's primary action even when Spotify moved DOM
            // focus to a secondary button. Never click to change panels.
            const source = focused === document.body && selected?.isConnected ? selected : focused;
            const row = source.closest('#main-view [data-testid="tracklist-row"]');
            if (key === "ArrowRight" && row) {
                const slot = playingPanel();
                const titles = slot && [...slot.querySelectorAll(playing)].filter(usable);
                const target = titles?.find(link => link.matches('[draggable=true]')) || titles?.[0];
                const origin = target && candidates(links[0]).find(item => row.contains(item));
                if (origin && enter(target)) {
                    panelReturn = origin;
                    current ??= links[0];
                    return true;
                }
            }
            if (!current) return sidebar();
            const items = candidates(current);
            if (current.button.id === "visus-search") {
                // React can replace the field after live search. Treat the
                // replacement as the origin of the next arrow, not a result.
                if (selected?.matches("input") && !selected.isConnected && focused === document.body && items.length)
                    focused = items[0];
                items.push(...candidates(links[0]));
            }
            if (!items.length) return sidebar();
            const next = step(items, items.includes(selected) ? selected : focused, key, column, tile);
            if (next.sidebar) return sidebar(current);
            if (next.el && enter(next.el)) column = next.column;
            return true;
        };

        // Remember only same-document transitions originating in a TV
        // selection. Never navigate out of Spotify or replay a saved click.
        const trail = [];
        let opening, restoring;
        function identity(el) {
            if (el.matches(libraryAction)) return el.parentElement.getAttribute("aria-labelledby");
            return (el.matches(music) ? el : tile(el).querySelector(music))?.getAttribute("href");
        }
        window.navigation?.addEventListener("currententrychange", event => {
            if (event.navigationType === "push" && opening?.key === event.from.key &&
                    performance.now() - opening.time < 3000) {
                trail.push({...opening, destination: navigation.currentEntry.key});
                if (trail.length > 20) trail.shift();
                // A library row stays mounted when the center pane changes.
                const old = opening.link.button.id === "visus-library" ? candidates(links[0])[0] : selected;
                restoring = {link: links[0], index: 0, column: 0, old,
                    key: navigation.currentEntry.key, until: performance.now() + 3000};
                requestAnimationFrame(restore);
                current = links[0];
                column = null;
            } else if (event.navigationType === "traverse" && trail.at(-1)?.key === navigation.currentEntry.key) {
                restoring = {...trail.pop(), until: performance.now() + 3000};
                requestAnimationFrame(restore);
            } else if (event.navigationType !== "replace") {
                trail.length = 0;
            }
            opening = null;
        });
        function restore() {
            if (!restoring) return;
            const {link, href, index, until, key} = restoring;
            if (navigation.currentEntry.key !== key || performance.now() > until || dialogOpen() ||
                    window.visusMusicConsent()) {
                restoring = null;
                return;
            }
            const items = candidates(link);
            // Prefer the original position when multiple shelves link to
            // the same album. Fall back to the URL if the order changed.
            const match = !href || (items[index] && identity(items[index]) === href)
                ? items[index] : items.find(el => identity(el) === href);
            if (!restoring.old?.isConnected && match && enter(match)) {
                current = restoring.section ?? link;
                column = restoring.column;
                restoring = null;
            } else setTimeout(restore, 100);
        }
        for (const [label, region, controls] of actions) {
            const button = document.createElement("button");
            button.id = "visus-" + label.toLowerCase();
            button.textContent = label;
            const link = {button, region, controls};
            links.push(link);
            button.onclick = event => {
                if (dialogOpen()) return;
                if (button.id === "visus-login" && event.isTrusted && event.currentTarget === document.activeElement &&
                        rail.hasAttribute("data-open") && !window.visusConsentPending?.() &&
                        typeof window.visusLoginPrompt === "function") {
                    window.visusLoginPrompt("");
                    return;
                }
                openSection(link);
            };
            rail.append(button);
        }
        window.addEventListener("pointerdown", () => {
            opening = restoring = null;
            clearSelection();
        }, true);
        window.addEventListener("focusin", event => {
            if (rail.contains(event.target)) current = null;
            else rail.removeAttribute("data-open");
            if (event.target !== selected && event.target.matches?.("input,textarea,[contenteditable=true]"))
                clearSelection();
        }, true);
        window.addEventListener("keydown", event => {
            // Next/Previous field hands focus to Spotify. Don't let a
            // stale D-pad selection (e.g. Skip) override OK on Queue.
            if (event.key === "Tab" && !event.altKey && !event.ctrlKey && !event.metaKey) {
                opening = restoring = null;
                clearSelection();
                return;
            }
            if (!rail.isConnected || event.isComposing || window.visusMusicConsent() ||
                    event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || dialogOpen() ||
                    document.activeElement?.closest('[aria-expanded=true],[role=dialog]')) return;
            const focused = selected?.isConnected ? selected : document.activeElement;
            if (event.key === "Enter" && current && !focused.matches("input,textarea,[contenteditable=true]")) {
                // Check before candidate lookup: a recycled href may no
                // longer be a music link, but Enter would still follow it.
                // Only a new selection can re-arm this row, never another OK.
                if (focused === selected && selectedResult && focused.href !== selectedResult.href) {
                    selectedResult.stale = true;
                    opening = null;
                }
                if (event.repeat || (focused === selected && selectedResult?.stale)) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    return;
                }
                const link = focused.closest(browse) ? links[0] : current;
                const index = candidates(link).indexOf(focused);
                if (index < 0) return;
                if (link === links[0] || link.button.id === "visus-library") {
                    // Results live in main, but Back must restore Search
                    // navigation so Up can return to the search field.
                    opening = {key: window.navigation?.currentEntry?.key, link, section: current, index, column,
                        href: identity(focused), time: performance.now()};
                }
                if (focused !== document.activeElement || !focused.matches("button,a[href]")) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    focused.click();
                }
                return;
            }
            if (event.key !== "Escape" || !current) return;
            const previous = trail.at(-1);
            if (current === links[0] && previous && previous.destination === navigation.currentEntry.key &&
                    navigation.entries()[navigation.currentEntry.index - 1]?.key === previous.key) {
                if (!event.repeat) history.back();
            } else if (!sidebar(current)) return;
            event.preventDefault();
            event.stopImmediatePropagation();
        }, true);
        const hint = document.createElement("span");
        rail.append(hint);
        function update() {
            const ready = document.querySelector(browse);
            const slot = ready && playingPanel();
            const previous = document.querySelector(panel);
            if (previous !== slot) {
                previous?.removeAttribute("data-visus-playing");
                slot?.setAttribute("data-visus-playing", "");
            }
            if (dialogOpen() || window.visusMusicConsent()) rail.removeAttribute("data-open");
            for (const link of links) {
                if (!link.last?.isConnected) link.last = null;
                // The compact guest player has a preview menu instead of
                // a direct email login button. OK still opens TV approval.
                const compactLogin = link.button.id === "visus-login" &&
                    typeof window.visusLoginPrompt === "function" &&
                    document.querySelector('#main [data-testid="preview-menu-button"]');
                const hidden = !compactLogin && !candidates(link).length;
                if (link.button.hidden !== hidden) link.button.hidden = hidden;
            }
            if (ready && !rail.isConnected) {
                document.documentElement.setAttribute("data-visus-music", "");
                document.body.append(rail);
            } else if (!ready && rail.isConnected) {
                current = null;
                rail.remove();
                document.documentElement.removeAttribute("data-visus-music");
            }
        }
        update();
        let pending = false;
        new MutationObserver(() => {
            if (pending) return;
            pending = true;
            setTimeout(() => { pending = false; update(); }, 350);
        }).observe(document.body, {
            subtree: true, childList: true, attributes: true,
            attributeFilter: ["disabled", "aria-disabled", "aria-hidden", "hidden", "inert"]
        });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", install, {once: true});
    else install();
})();
