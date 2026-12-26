"""VR1 headless TV fixture only. No transport, synthesis, samples or device APIs."""
from dataclasses import dataclass


@dataclass(frozen=True, eq=False)
class Screen:
    # Each opaque handle denotes one generation, not a reusable label.
    attempt: object  # One TV/session and its one accepted Picks presentation.
    audience: object
    destination: object  # Deliberately selected output, including route generation.
    cards: tuple
    selected: int  # Injected current index. Not a way to navigate to a card.
    expires_ms: int


class Discard:
    """Only records fictional inputs and counts. No sample data, queue or fallback."""

    def __init__(self):
        self.requests = []
        self.writes = []
        self.flushed = False
        self.completed = False
        self.unknown = False

    def prepare(self, title, reason):
        self.requests.append((title, reason))

    def write(self, route):
        self.writes.append(route)


class ReadOnce:
    """One optional attachment at visual acceptance, never on refresh/reconnect."""

    def __init__(self, screen, owner, clock, sink, *, reviewed_cards, verified_output,
                 private=False, headphones=False):
        self.screen = screen
        self.visible = screen
        self.output = verified_output
        self.owner = owner
        self.clock = clock
        self.last = -1
        self.sink = sink
        self.phase = "visual"
        self.details_open = False
        self.ticket = None
        self.decision = None
        # The synthetic owner is separate from the visual sender. An old
        # sender or a missing output cannot remove or change accepted Picks.
        try:
            # Take the single attachment even on local denial. Otherwise a
            # rebuilt consumer could pick it up after output recovery. This
            # does not claim a read or start preparation.
            decision = owner.decision()
            if type(decision) is not tuple or len(decision) != 7:
                return
            if (screen.attempt is None or screen.audience is None or screen.destination is None
                    or verified_output is not screen.destination or screen.cards != reviewed_cards
                    or type(screen.selected) is not int or type(screen.expires_ms) is not int
                    or (private and not headphones)):
                return
            attempt, audience, destination, index, title, reason, deadline = decision
            if (attempt is not screen.attempt or audience is not screen.audience
                    or destination is not screen.destination or type(index) is not int
                    or index != screen.selected or not 0 <= index < len(screen.cards)
                    or type(title) is not str or type(reason) is not str
                    or (title, reason) != screen.cards[index] or type(deadline) is not int
                    or not callable(owner.claim) or not callable(owner.wait_closed)):
                return
            self.decision = decision
            if self.current():
                self.phase = "ready"
        except Exception:
            self.stop()

    def update(self, visible, output):
        # The host publishes a new immutable screen on any focus, selection,
        # audience, scene or session change. Loss precedes any restoration.
        self.visible, self.output = visible, output
        if visible is not self.screen or output is not self.screen.destination:
            self.stop()

    def details(self, screen, index):
        # A simulated presentation fact, not the owner's decision. Ordinary
        # OK opens Details only. Back and any mismatched focus end eligibility.
        if screen is not self.screen or type(index) is not int or index != self.screen.selected:
            self.details_open = False
            self.stop()
        elif self.phase == "ready" and self.current():
            self.details_open = True

    def current(self):
        try:
            now = self.clock()
            if (self.phase not in ("complete", "retired") and self.visible is self.screen
                    and self.output is self.screen.destination and type(now) is int
                    and max(0, self.last) <= now < min(self.screen.expires_ms, self.decision[-1])
                    and self.owner.current(self.decision, now) is True):
                self.last = now
                return True
        except Exception:
            pass
        self.stop()
        return False

    def stop(self):
        # Also called synchronously on every local loss, even a transient
        # one. No transition back from retired, including a namesake route.
        if self.phase not in ("complete", "retired"):
            self.sink.flushed = bool(self.sink.requests)
            self.phase = "retired"
            self.ticket = None

    async def watch(self):
        try:
            await self.owner.wait_closed()
        finally:
            self.stop()

    def result_lost(self, ticket):
        # A discard marker may already have crossed the synthetic boundary.
        # This result is independent of the visual film receipt.
        if ticket is not None and ticket is self.ticket and self.sink.writes:
            self.sink.unknown = True
            self.stop()

    def local(self, source, key, *, repeat=False):
        # Injected event provenance, NOT an authentication mechanism.
        if key == "stop":
            self.stop()
            return
        if source != "local" or not self.details_open:
            return
        # Up leaves the Read control. Never keep its OK armed across
        # navigation, even if a held direction generated that movement.
        if key not in ("down", "ok"):
            self.stop()
            return
        if repeat:
            return
        if self.phase == "ready" and key == "down" and self.current():
            self.phase = "read-once"
        elif self.phase == "read-once" and key == "ok" and self.current():
            self.phase = "pending"
            self.ticket = object()

    def step(self, ticket):
        """One synthetic callback. Each stage consumes a different identity."""
        if ticket is None or ticket is not self.ticket or not self.details_open or not self.current():
            return
        self.ticket = None
        try:
            if self.phase == "pending":
                if self.owner.claim(self.decision, self.last) is not True or not self.current():
                    self.stop()
                    return
                self.phase = "prepared"
                self.sink.prepare(*self.screen.cards[self.screen.selected])
            elif self.phase in ("prepared", "writing"):
                self.phase = "writing" if self.phase == "prepared" else "draining"
                self.sink.write(self.screen.destination)
            elif self.phase == "draining":
                # Empty queue isn't completion. A separate simulated drain
                # callback, still under every original constraint, is required.
                self.sink.completed = True
                self.phase = "complete"
                return
            else:
                self.stop()
                return
        except Exception:
            if self.phase in ("writing", "draining"):
                self.sink.unknown = True
            self.stop()
            return
        if self.phase != "retired":
            self.ticket = object()
