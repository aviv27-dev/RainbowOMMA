"""Add one agent to an installed registry. Run with python3 -I ~/bin/rainbow_setup.py."""
from __future__ import annotations

import importlib.util
import os
import socket
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rainbow_settings as settings  # noqa: E402
from rainbow_i18n import t  # noqa: E402


def load(file):
    spec = importlib.util.spec_from_file_location(file.stem, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bo = load(HERE / "browser-owner.py")


class Plan(NamedTuple):
    name: str
    color: str
    port: int
    profile: str


def available(port):
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def preview(path, name, color, port=None):
    if path.is_symlink():
        raise ValueError(t("setup.registry"))
    agents = bo.registry(path)
    name = name.strip().lower()
    if not bo.NAME_RE.fullmatch(name) or name == "human" or name.startswith("human-"):
        raise ValueError(t("panel.bad_name"))
    if name in agents:
        raise ValueError(t("panel.exists"))
    if not settings.HEX.fullmatch(color):
        raise ValueError(t("panel.bad_color"))
    color = settings.coerce(settings.field("agent", "color"), color)
    profile = f"~/agents/{name}-profile"
    target = Path(profile).expanduser()
    if (target.parent.is_symlink() or os.path.lexists(target) or " " in str(target)
            or (target.parent.exists() and not target.parent.is_dir())):
        raise ValueError(t("setup.profile"))
    reserved = set(bo.human_ports(path))
    for agent in agents.values():
        other = Path(agent["profile"])
        if target.resolve().is_relative_to(other) or other.is_relative_to(target.resolve()):
            raise ValueError(t("setup.profile"))
        reserved.add(agent["port"])
    for candidate in range(9222, 9300):
        if (port is not None and candidate != port) or candidate in reserved:
            continue
        lo, hi = bo.port_range(None, candidate)
        if any(a <= candidate <= b or (a <= hi and lo <= b)
               for a, b in (agent["ports"] for agent in agents.values())):
            continue
        if not any(lo <= p <= hi for p in reserved) and available(candidate):
            return Plan(name, color, candidate, profile)
    raise ValueError(t("panel.no_port") if port is None else t("setup.port_busy"))


def save(path, plan):
    """Recheck the confirmed choices under the settings lock. Never substitute another port."""
    backup = None

    def add(raw):
        if preview(path, plan.name, plan.color, plan.port) != plan:
            raise ValueError(t("setup.changed"))
        raw["agents"][plan.name] = dict(label=plan.name, color=plan.color, port=plan.port, profile=plan.profile)

    def validate(candidate):
        nonlocal backup
        bo.registry(candidate)
        old = path.read_bytes()
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=".rainbow-setup-", suffix=".bak")
        backup = Path(name)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(old)
                f.flush()
                os.fsync(f.fileno())
        except BaseException:
            backup.unlink(missing_ok=True)
            raise

    settings.write(add, path, check=validate)
    return backup


def main():
    try:
        name = input(t("setup.name"))
        color = input(t("setup.color")).strip() or "#7E57C2"
        port = input(t("setup.port")).strip()
        plan = preview(bo.REGISTRY, name, color, int(port) if port else None)
        print(t("setup.preview", **plan._asdict()))
        if input(t("setup.confirm")).strip().lower() not in ("yes", t("setup.yes")):
            print(t("setup.cancel"))
            return 0
        backup = save(bo.REGISTRY, plan)
    except (EOFError, KeyboardInterrupt):
        print(t("setup.cancel"))
        return 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(t("setup.failed"), exc, file=sys.stderr)
        return 1
    print(t("setup.saved", path=backup))
    doctor = load(HERE / "rainbowomma-doctor.py")
    if hasattr(doctor, "guard_checks"):
        for row in doctor.guard_checks():
            print(row["check"], row["detail"], row["fix"])
    else:
        print(t("setup.doctor"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
