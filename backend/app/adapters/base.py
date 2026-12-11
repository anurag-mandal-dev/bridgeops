from dataclasses import dataclass


class TargetError(Exception):
    pass


@dataclass(frozen=True)
class TargetStatus:
    id: str
    name: str
    configured: bool
    connected: bool
    status: str
    detail: str | None = None
