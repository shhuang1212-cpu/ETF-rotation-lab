"""Session-local compatibility boundary for Phase 7/8 demo objects.

Streamlit may retain Python instances after a source update. A stale class can
fail an exact-type check; even a current class can hold old instance state.
Never migrate old identities, tokens, or grants. Reset only the demo namespaces
and leave the rest of the app (including the ledger) untouched.
"""
from . import membership as mem, advisor_service as svc


class SandboxInitializationError(RuntimeError):
    """Expected sandbox initialization failure; UI shows a safe recovery hint."""


def _keys(state, *prefixes):
    return [key for key in state if isinstance(key, str) and key.startswith(prefixes)]


def _discard(state, *prefixes):
    keys = _keys(state, *prefixes)
    for key in keys:
        del state[key]
    return bool(keys)


def _current_members(value):
    return (
        type(value) is mem.Sandbox
        and getattr(value, "_session_schema", None) == mem.SESSION_SCHEMA
        and callable(getattr(value, "advisor_checkup", None))
        and all(type(getattr(value, name, None)) is dict for name in
                ("_policy", "_profiles", "_sessions", "_bindings", "_challenges", "_snapshots"))
        and type(getattr(value, "_audit", None)) is list
        and hasattr(value, "today")
    )


def _current_advisor(value, members):
    return (
        type(value) is svc.Sandbox
        and getattr(value, "_session_schema", None) == svc.SESSION_SCHEMA
        and getattr(value, "_members", None) is members
        and type(getattr(value, "_sessions", None)) is dict
        and type(getattr(value, "_grants", None)) is dict
        and type(getattr(value, "_audit", None)) is list
    )


def ensure_members(state, today):
    """Return (current membership sandbox, discarded old demo state?)."""
    try:
        value = state.get("member7_service")
        if _current_members(value):
            return value, False
        # A replacement member sandbox must never inherit an old advisor grant.
        reset = _discard(state, "member7_", "advisor8_")
        value = mem.Sandbox(today)
        if not _current_members(value):
            raise ValueError("Incompatible membership module")
        state["member7_service"] = value
        return value, reset
    except (ValueError, TypeError, AttributeError) as exc:
        _discard(state, "member7_", "advisor8_")
        raise SandboxInitializationError("Membership initialization failed") from exc


def ensure_advisor(state, today):
    """Return (members, advisor, member reset?, advisor-only reset?)."""
    members, member_reset = ensure_members(state, today)
    try:
        value = state.get("advisor8_service")
        if _current_advisor(value, members):
            return members, value, member_reset, False
        reset = _discard(state, "advisor8_")
        value = svc.Sandbox(members)
        if not _current_advisor(value, members):
            raise ValueError("Incompatible advisor module")
        state["advisor8_service"] = value
        return members, value, member_reset, reset
    except (ValueError, TypeError, AttributeError) as exc:
        _discard(state, "advisor8_")
        raise SandboxInitializationError("Advisor initialization failed") from exc
