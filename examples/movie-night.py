"""Local demo for “Recommend a comedy for tonight.” Fictional data only."""
import json
import subprocess


PAGES = [
    [
        ("Late Checkout", "2024 · 94 min", "A hotel clerk and a runaway bride have one night to find a missing suitcase. A fast-paced comedy with a little romance."),
        ("Two Left Skis", "2023 · 87 min", "Two rival ski instructors swap classes by mistake. A light mountain comedy with plenty of physical humor."),
        ("The Last Ferry", "2025 · 99 min", "An island's only ferry breaks down just before a wedding. The guests have to improvise a rescue, a cake and a band."),
        ("Small Change", "2021 · 92 min", "A family inherits a laundromat and its resident chess club. A warm ensemble comedy with a quiet ending."),
    ],
    [
        ("Extra Olives", "2025 · 91 min", "One misdelivered pizza starts a neighborhood rivalry. A quick, low-stakes comedy."),
        ("Cloud Nine", "2022 · 96 min", "Two weather presenters compete for the same forecast. A gentle workplace comedy."),
        ("Open Rehearsal", "2024 · 88 min", "A village choir enters the wrong competition. A musical comedy about second chances."),
        ("The Spare Key", "2023 · 93 min", "Two identical apartments, two visiting families and a very confused cat. A classic farce."),
    ],
]


def page(number):
    cards = [
        {"id": f"film-{number}-{i}", "kind": "recommendation", "text": title,
         "detail": detail + " · Demo", "reason": reason}
        for i, (title, detail, reason) in enumerate(PAGES[number])
    ]
    cards.append({"id": "more", "kind": "button",
                  "text": "Show more" if not number else "Previous picks"})
    return {"components": cards}


def call(action, data):
    return json.loads(subprocess.check_output(
        ["visusctl", "overlay." + action, json.dumps(data)], text=True))["overlay"]


def main():
    with subprocess.Popen(["visusctl", "watch"], stdout=subprocess.PIPE, text=True) as watch:
        try:
            if not watch.stdout.readline():
                raise SystemExit("Local Core is unavailable")
            number = 0
            current = call("show", dict(page(number), type="picks", focus=True, duration=90000,
                                       title="Comedies for tonight",
                                       text="Demo   ·   OK for details   ·   Back to dismiss"))
            for line in watch.stdout:
                message = json.loads(line)
                if message.get("event") == "heartbeat":
                    if (call("status", {}) or {}).get("id") != current["id"]:
                        break
                if message.get("event") != "overlay":
                    continue
                layers = message["layers"]
                if (layers.get("overlay") or {}).get("id") != current["id"]:
                    break
                ref = {"id": current["id"], "revision": current["revision"]}
                if layers.get("event") == dict(ref, component="more"):
                    number = 1 - number
                    current = call("update", dict(ref, patch=page(number)))
        finally:
            watch.terminate()


if __name__ == "__main__":
    main()
