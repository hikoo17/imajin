"""Admin port inventory and firewall-control request and response types."""

from ipaddress import IPv4Network
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


FirewallTarget = Literal["vps", "mikrotik"]
PortProtocol = Literal["tcp", "udp"]
DesiredPortState = Literal["open", "closed"]
MAX_VPS_LISTENERS = 64


class FirewallPort(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: PortProtocol
    port: Annotated[int, Field(strict=True, ge=1, le=65535)]
    source: IPv4Network
    state: Literal["open", "closed", "unavailable"]
    interface: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,14}$")] | None = None


class FirewallAllowRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: Literal["tcp", "udp", "any"]
    ports: Annotated[str, Field(pattern=r"^[0-9,-]+$", max_length=80)] | None
    source: IPv4Network | None


class FirewallPortList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    configured: Annotated[bool, Field(strict=True)]
    rules: list[FirewallPort] = Field(max_length=32)
    inventory: Annotated[list[FirewallAllowRule], Field(max_length=64)] | None = None


class FirewallPortChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: DesiredPortState


class VpsListener(BaseModel):
    protocol: PortProtocol
    port: Annotated[int, Field(ge=1, le=65535)]
    scope: Literal["network", "loopback"]


class VpsListenerList(BaseModel):
    ports: list[VpsListener] = Field(max_length=MAX_VPS_LISTENERS)
    truncated: bool
