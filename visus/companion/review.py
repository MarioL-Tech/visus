"""One private desktop review for a trusted Actuarius owner process.

No credentials, provider, listener or TV access here. Run this file directly
for a local, fictional preview that cannot transmit anything.
"""
import asyncio
import math
import threading
import time
import tkinter as tk

INK = "#101620"
PANEL = "#192333"
TEXT = "#f3f6fa"
MUTED = "#b5c3d6"
MINT = "#87f5cf"
_active = threading.Lock()


class Review:
    def __init__(self, window, preview, *, demo=False):
        self.window = window
        self.decision = None
        self.deadline = time.monotonic() + 70
        self.demo = demo
        window.title("Actuarius · Review on this computer")
        window.configure(bg=INK, padx=24, pady=20)
        width = min(780, window.winfo_screenwidth() - 64)
        height = min(680, window.winfo_screenheight() - 96)
        if width < 600 or height < 420:
            raise ValueError("A larger private display is required")
        window.geometry(f"{width}x{height}")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.decline)
        window.bind("<Escape>", self.decline)

        heading = tk.Frame(window, bg=INK)
        heading.pack(fill="x")
        label = "ACTUARIUS    /    SAMPLE ONLY" if demo else "ACTUARIUS    /    PRIVATE REVIEW"
        tk.Label(heading, text=label, bg=INK, fg=MINT, font=("Sans", -13, "bold")).pack(side="left")
        self.clock = tk.Label(heading, bg=INK, fg=MUTED, font=("Sans", -14))
        self.clock.pack(side="right")
        tk.Label(window, text="Show these films on Visus?", bg=INK, fg=TEXT,
                 font=("Sans", -26, "bold")).pack(anchor="w", pady=(8, 12))

        actions = tk.Frame(window, bg=INK)
        actions.pack(side="bottom", fill="x", pady=(16, 0))
        style = dict(font=("Sans", -15, "bold"), relief="flat", borderwidth=0,
                     highlightbackground=INK, highlightcolor=MINT, padx=18, pady=11)
        self.cancel = tk.Button(actions, text="Decline", command=self.decline,
                                bg=PANEL, fg=TEXT, **style)
        self.cancel.pack(side="left")
        self.send = tk.Button(actions, text="Preview only" if demo else "Show once",
                              state="disabled", command=self.accept, bg=PANEL,
                              disabledforeground=MUTED, activebackground=MINT, **style)
        self.send.pack(side="right")
        self.consent = tk.BooleanVar(window, False)
        self.check = tk.Checkbutton(actions, text="I reviewed the text and audience",
                                    variable=self.consent, command=self.ready,
                                    font=("Sans", -14), state="disabled", fg=TEXT,
                                    disabledforeground=MUTED, selectcolor=PANEL, bg=INK,
                                    activeforeground=MINT, activebackground=INK,
                                    highlightbackground=INK, highlightcolor=MINT)
        self.check.pack(side="right", padx=12)

        paper = tk.Frame(window, bg=PANEL)
        paper.pack(fill="both", expand=True)
        self.body = tk.Text(paper, wrap="word", borderwidth=0, highlightthickness=0,
                            exportselection=False, padx=20, pady=14, spacing2=3,
                            bg=PANEL, fg=TEXT, font=("Sans", -16), cursor="arrow")
        bar = tk.Scrollbar(paper, command=self.body.yview)
        bar.pack(side="right", fill="y")
        self.body.configure(yscrollcommand=bar.set)
        self.body.pack(fill="both", expand=True)
        self.body.tag_configure("section", foreground=MINT, font=("Sans", -13, "bold"), spacing1=10)
        self.body.tag_configure("title", font=("Sans", -19, "bold"), spacing1=4, spacing3=4)
        self.body.tag_configure("note", foreground=MUTED, spacing3=6)
        self.body.tag_configure("warning", foreground="#ffd59b", spacing1=8, spacing3=6)
        put = self.body.insert
        put("end", "DESTINATION\n", "section")
        put("end", preview.origin + "\n", "title")
        put("end", preview.notice + "\n", "warning")
        put("end", "Paired browsers: " + ("   ·   ".join(preview.paired_browsers) or "None") + "\n", "note")
        for index, (title, reason) in enumerate(preview.cards, 1):
            put("end", f"FILM  {index:02}    /    AI SUGGESTION\n", "section")
            put("end", title + "\n", "title")
            put("end", reason + "\n", "note")
        put("end", "Availability unknown. This will not start playback.", "warning")
        self.body.configure(state="disabled")
        self.cancel.focus_set()

    def ready(self):
        at_end = self.body.yview()[1] >= 1 and self.body.winfo_viewable()
        if not at_end:
            self.consent.set(False)
        enabled = at_end and self.consent.get()
        self.check.configure(state="normal" if at_end else "disabled")
        self.send.configure(state="normal" if enabled else "disabled", bg=MINT if enabled else PANEL, fg=INK)
        return enabled

    def decline(self, *_):
        self.decision = False

    def accept(self):
        if self.decision is None and self.ready() and time.monotonic() < self.deadline:
            self.decision = not self.demo

    async def wait(self):
        while self.decision is None:
            left = self.deadline - time.monotonic()
            if left <= 0:
                return False
            self.clock.configure(text=f"{math.ceil(left)} s remaining")
            self.window.update()
            self.ready()
            if self.decision is None:
                await asyncio.sleep(.05)
        return self.decision and time.monotonic() < self.deadline


async def review(preview, *, demo=False):
    """Call on the main thread of the authenticated private owner host."""
    if not _active.acquire(blocking=False):
        return False
    try:
        window = tk.Tk()
        try:
            return await Review(window, preview, demo=demo).wait()
        finally:
            window.destroy()
    finally:
        _active.release()


if __name__ == "__main__":
    from actuarius import Preview

    sample = Preview("https://tv.example.invalid:8789", ("1234-ABCD-EF00", "5678-DCBA-0012"),
                     (("Snow Moon", "A gentle mystery set in a snowbound mountain village."),
                      ("Paper Sun", "Two friends try to save a tiny cinema in this quiet comedy.")))
    asyncio.run(review(sample, demo=True))
