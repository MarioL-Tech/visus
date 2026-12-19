// Jellyfin Web owns all navigation. Keep its selection visible even after
// a phone/CEC key's temporary Wayland keyboard disconnects (:focus is lost).
(() => {
    if (window !== top) return;
    let selected;
    function highlight() {
        const active = document.activeElement;
        if (selected === active) return;
        selected?.removeAttribute("data-visus-selected");
        selected = null;
        if (!active || active === document.body || !document.documentElement.classList.contains("layout-tv")) return;
        selected = active;
        selected.setAttribute("data-visus-selected", "");
    }
    window.addEventListener("DOMContentLoaded", () => {
        const style = document.createElement("style");
        style.textContent = `
            .layout-tv [data-visus-selected]:not(.card),
            .layout-tv .card[data-visus-selected] > .cardBox {
                outline: 5px solid #9de4ff !important;
                outline-offset: -3px !important;
                border-radius: 8px;
            }`;
        document.head.append(style);
        highlight();
    });
    window.addEventListener("focusin", highlight, true);
    window.addEventListener("focusout", () => requestAnimationFrame(highlight), true);
    window.addEventListener("keydown", () => requestAnimationFrame(highlight), true);
})();
