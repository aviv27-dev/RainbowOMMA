"""Offline synthetic permission preview. python3 -I tools/permission_preview.py he > preview.html"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from rainbow_i18n import M  # noqa: E402

# Times are integer minutes on a synthetic clock. No source of live policy or identity.
REVISION = 7
ESCALATE = 5
DEADLINE = 15
ACTION = "dismiss-test-dialog"


class Agent(NamedTuple):
    scope: str
    owner: str
    resource: str
    operations: tuple[str, ...]
    expires: int
    revision: int = REVISION


class Grant(NamedTuple):
    subject: str
    role: str
    scope: str
    resource: str
    operation: str
    expires: int
    revision: int = REVISION


AGENTS = {
    "alpha": Agent("personal", "human", "private", (), 30),
    "bravo": Agent("team-a", "owner-a", "dialog-a", (ACTION,), 30),
    "charlie": Agent("enterprise-b", "owner-b", "dialog-b", (ACTION,), 30),
}
GRANTS = (
    Grant("primary-a", "primary", "team-a", "dialog-a", ACTION, 30),
    Grant("backup-a", "backup", "team-a", "dialog-a", ACTION, 12),
    Grant("primary-b", "primary", "enterprise-b", "dialog-b", ACTION, 30),
    Grant("backup-b", "backup", "enterprise-b", "dialog-b", ACTION, 30),
)


def preview(agent, subject, minute, *, resource, operation=ACTION, revision=REVISION,
            refused=False, permanent_failure=False, grants=GRANTS):
    """Return only an explanation code for a hypothetical responder. Never issues an approval."""
    row = AGENTS.get(agent)
    if not row or row.scope == "personal" or resource != row.resource:
        return "hidden"
    candidates = [g for g in grants if g.subject == subject and g.scope == row.scope
                  and g.resource == resource and g.role in ("primary", "backup")]
    if subject != row.owner and len(candidates) != 1:
        return "hidden"
    if type(minute) is not int or minute < 0 or minute >= DEADLINE:
        return "expired"
    if type(revision) is not int or revision != REVISION:
        return "stale"
    if row.revision != revision or minute >= row.expires:
        return "stale"
    if subject == row.owner:
        return "self"
    grant = candidates[0]
    if grant.revision != revision or minute >= grant.expires:
        return "stale"
    if operation != ACTION or operation not in row.operations or grant.operation != operation:
        return "blocked"
    if refused:
        return "refused"
    if grant.role == "backup" and minute < ESCALATE and not permanent_failure:
        return "waiting"
    return "eligible"


def examples():
    """The HTML contains synthetic scenarios only. Its controls select precomputed outcomes."""
    for agent in ("bravo", "charlie"):
        row = AGENTS[agent]
        for role in ("primary", "backup"):
            subject = next(g.subject for g in GRANTS if g.scope == row.scope and g.role == role)
            for minute in (0, ESCALATE, 12, DEADLINE):
                cases = {
                    "normal": {}, "unreachable": {"permanent_failure": True},
                    "prior": {"refused": True}, "forbidden": {"operation": "send"},
                    "own": {"subject": row.owner}, "out": {"subject": subject[:-1] + ("b" if agent == "bravo" else "a")},
                    "old": {"revision": REVISION - 1},
                }
                for case, change in cases.items():
                    params = dict(subject=subject, resource=row.resource)
                    params.update(change)
                    yield (agent, role, minute, case), preview(agent, minute=minute, **params)


def render(lang):
    strings = {k[8:]: v[lang] for k, v in M.items() if k.startswith("preview.")}
    data = {"text": strings, "outcomes": {".".join(map(str, k)): v for k, v in examples()},
            "minutes": [0, ESCALATE, 12, DEADLINE], "revision": REVISION}
    return (Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
            .replace("__LANG__", lang).replace("__DIR__", "rtl" if lang == "he" else "ltr")
            .replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")))


if __name__ == "__main__":
    if sys.argv[1:] not in (["en"], ["he"]):
        raise SystemExit("python3 -I tools/permission_preview.py en|he")
    print(render(sys.argv[1]))
