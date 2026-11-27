"""Admin firewall-control request and response types."""

from ipaddress import IPv4Network
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


FirewallTarget = Literal["vps", "mikrotik"]
PortProtocol = Literal["tcp", "udp"]
DesiredPortState = Literal["open", "closed"]


class FirewallPort(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: PortProtocol
    port: Annotated[int, Field(strict=True, ge=1, le=65535)]
    source: IPv4Network
    state: Literal["open", "closed", "unavailable"]


class FirewallPortList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    configured: Annotated[bool, Field(strict=True)]
    rules: list[FirewallPort] = Field(max_length=32)


class FirewallPortChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: DesiredPortState
