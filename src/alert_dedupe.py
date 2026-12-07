# Alert de-duplication, ported from Workday-Monitor (src/monitor.py).
#
# A failed run is identified by integration name + initiated-on time, so the
# same failure is alerted once no matter how often it is checked, while a new
# failed run of the same integration (new initiated-on) alerts again.
# Workday-Monitor kept this in an in-memory set, which forgot everything on
# restart; here it is stored in logs/alerted_failures.json (git-ignored).

import json
import os

DEFAULT_PATH = os.path.join("logs", "alerted_failures.json")


class AlertDeduper:
    def __init__(self, path: str = DEFAULT_PATH):
        self.path = path
        self._keys = self._load()

    @staticmethod
    def key(failure: dict) -> str:
        name = failure.get("integration_name") or failure.get("name") or failure.get("app_name") or "unknown"
        started = failure.get("initiated_on") or failure.get("last_refresh") or ""
        return f"{name}|{started}"

    def already_alerted(self, failure: dict) -> bool:
        return self.key(failure) in self._keys

    def mark_alerted(self, failure: dict) -> None:
        self._keys.add(self.key(failure))
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(sorted(self._keys), f, indent=1)

    def _load(self) -> set:
        try:
            with open(self.path, encoding="utf-8") as f:
                return set(json.load(f))
        except (FileNotFoundError, json.JSONDecodeError):
            return set()
