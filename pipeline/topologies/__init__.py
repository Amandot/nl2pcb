"""
Topology registry and factory for all 5 reference topologies.
"""

from typing import Dict, Type
from .base import BaseTopology, CircuitSpec, Component, Pin, Net
from .buck import BuckConverterTopology
from .boost import BoostConverterTopology
from .ldo import LDOTopology
from .opamp_filter import OpAmpFilterTopology
from .mcu_board import MCUBoradTopology

TOPOLOGY_REGISTRY: Dict[str, Type[BaseTopology]] = {
    "buck": BuckConverterTopology,
    "boost": BoostConverterTopology,
    "ldo": LDOTopology,
    "opamp_filter": OpAmpFilterTopology,
    "mcu_board": MCUBoradTopology,
}


def get_topology(name: str) -> BaseTopology:
    if name not in TOPOLOGY_REGISTRY:
        raise ValueError(f"Unknown topology '{name}'. Available: {list(TOPOLOGY_REGISTRY.keys())}")
    return TOPOLOGY_REGISTRY[name]()


__all__ = [
    "BaseTopology",
    "CircuitSpec",
    "Component",
    "Pin",
    "Net",
    "TOPOLOGY_REGISTRY",
    "get_topology",
    "BuckConverterTopology",
    "BoostConverterTopology",
    "LDOTopology",
    "OpAmpFilterTopology",
    "MCUBoradTopology",
]
