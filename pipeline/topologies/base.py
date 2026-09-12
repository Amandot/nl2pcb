"""
Base classes and primitives for Circuit Topologies in NL2PCB pipeline.
Provides standardized component footprints, pin definitions, netlists,
and circuit models across all 5 reference topologies.
"""

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Tuple, Optional, Any
import numpy as np
import json


@dataclass
class Pin:
    num: str
    name: str
    net: str
    pin_type: str = "passive"  # power_in, power_out, passive, input, output, switch_node, sensitive
    dx_mm: float = 0.0  # Relative X offset from component center in mm
    dy_mm: float = 0.0  # Relative Y offset from component center in mm
    pad_w_mm: float = 0.8
    pad_h_mm: float = 0.8


@dataclass
class Component:
    refdes: str
    value: str
    footprint: str
    width_mm: float
    height_mm: float
    pins: List[Pin] = field(default_factory=list)
    is_ic: bool = False
    is_critical_em: bool = False  # e.g., switching FET, inductor, crystal
    description: str = ""
    # Placement state (populated during placement phase)
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0  # 0, 90, 180, 270 degrees
    layer: str = "F.Cu"    # Top copper by default

    def get_absolute_pins(self) -> List[Tuple[str, str, float, float]]:
        """Returns list of (pin_num, pin_name, abs_x, abs_y) rotated and translated."""
        rad = np.radians(self.rotation)
        cos_a = np.cos(rad)
        sin_a = np.sin(rad)
        abs_pins = []
        for pin in self.pins:
            # Rotate relative pin coordinates
            rx = pin.dx_mm * cos_a - pin.dy_mm * sin_a
            ry = pin.dx_mm * sin_a + pin.dy_mm * cos_a
            abs_pins.append((pin.num, pin.name, self.x + rx, self.y + ry))
        return abs_pins


@dataclass
class Net:
    name: str
    net_type: str = "signal"  # power, gnd, switch, sensitive_analog, clock, signal
    pin_refs: List[Tuple[str, str]] = field(default_factory=list)  # (refdes, pin_num)
    is_high_frequency: bool = False
    is_high_current: bool = False
    is_sensitive: bool = False


@dataclass
class CircuitSpec:
    circuit_id: str
    topology: str
    params: Dict[str, Any]
    components: Dict[str, Component]
    nets: Dict[str, Net]
    board_width_mm: float = 50.0
    board_height_mm: float = 40.0
    layer_count: int = 2

    def to_dict(self) -> Dict[str, Any]:
        """Convert to JSON-serializable dictionary."""
        return {
            "circuit_id": self.circuit_id,
            "topology": self.topology,
            "params": self.params,
            "board_width_mm": self.board_width_mm,
            "board_height_mm": self.board_height_mm,
            "layer_count": self.layer_count,
            "components": {k: asdict(v) for k, v in self.components.items()},
            "nets": {k: asdict(v) for k, v in self.nets.items()}
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CircuitSpec":
        components = {}
        for ref, cdata in data["components"].items():
            pins = [Pin(**p) for p in cdata.pop("pins", [])]
            components[ref] = Component(pins=pins, **cdata)
        nets = {}
        for nname, ndata in data["nets"].items():
            # pin_refs as tuples
            ndata["pin_refs"] = [tuple(p) for p in ndata.get("pin_refs", [])]
            nets[nname] = Net(**ndata)
        return cls(
            circuit_id=data["circuit_id"],
            topology=data["topology"],
            params=data["params"],
            components=components,
            nets=nets,
            board_width_mm=data.get("board_width_mm", 50.0),
            board_height_mm=data.get("board_height_mm", 40.0),
            layer_count=data.get("layer_count", 2)
        )

    def to_ato(self) -> str:
        """Export circuit to atopile (.ato) format."""
        lines = [
            f"# Auto-generated atopile file for {self.circuit_id} ({self.topology})",
            f"import Resistor, Capacitor, Inductor from \"generics/passives.ato\"",
            "",
            f"module {self.topology.capitalize()}_{self.circuit_id}:",
            f"    # Parameters:"
        ]
        for k, v in self.params.items():
            lines.append(f"    # {k} = {v}")
        lines.append("")
        lines.append("    # Components")
        for ref, c in self.components.items():
            comp_type = "Component"
            if ref.startswith("R"): comp_type = "Resistor"
            elif ref.startswith("C"): comp_type = "Capacitor"
            elif ref.startswith("L"): comp_type = "Inductor"
            lines.append(f"    {ref} = new {comp_type}")
            lines.append(f"    {ref}.value = \"{c.value}\"")
            lines.append(f"    {ref}.footprint = \"{c.footprint}\"")
        lines.append("")
        lines.append("    # Signal and Power Connections")
        for net_name, net in self.nets.items():
            if len(net.pin_refs) > 1:
                refs_str = " ~ ".join([f"{r}.p{p}" for r, p in net.pin_refs])
                lines.append(f"    {refs_str}  # Net: {net_name}")
        return "\n".join(lines)


# Footprint geometry library with realistic physical dimensions (in mm)
FOOTPRINT_LIBRARY = {
    "R0402": {"width": 1.0, "height": 0.5, "pads": [(-0.5, 0, 0.5, 0.6), (0.5, 0, 0.5, 0.6)]},
    "R0603": {"width": 1.6, "height": 0.8, "pads": [(-0.8, 0, 0.6, 0.9), (0.8, 0, 0.6, 0.9)]},
    "R0805": {"width": 2.0, "height": 1.25, "pads": [(-1.0, 0, 0.8, 1.3), (1.0, 0, 0.8, 1.3)]},
    "R1206": {"width": 3.2, "height": 1.6, "pads": [(-1.5, 0, 1.0, 1.7), (1.5, 0, 1.0, 1.7)]},
    "C0402": {"width": 1.0, "height": 0.5, "pads": [(-0.5, 0, 0.5, 0.6), (0.5, 0, 0.5, 0.6)]},
    "C0603": {"width": 1.6, "height": 0.8, "pads": [(-0.8, 0, 0.6, 0.9), (0.8, 0, 0.6, 0.9)]},
    "C0805": {"width": 2.0, "height": 1.25, "pads": [(-1.0, 0, 0.8, 1.3), (1.0, 0, 0.8, 1.3)]},
    "C1206": {"width": 3.2, "height": 1.6, "pads": [(-1.5, 0, 1.0, 1.7), (1.5, 0, 1.0, 1.7)]},
    "C1210": {"width": 3.2, "height": 2.5, "pads": [(-1.5, 0, 1.0, 2.6), (1.5, 0, 1.0, 2.6)]},
    "C_ELEC_6.3x5.8": {"width": 6.6, "height": 6.6, "pads": [(-2.6, 0, 2.0, 1.6), (2.6, 0, 2.0, 1.6)]},
    "L_SMD_4x4": {"width": 4.0, "height": 4.0, "pads": [(-1.6, 0, 1.2, 3.5), (1.6, 0, 1.2, 3.5)]},
    "L_SMD_6x6": {"width": 6.0, "height": 6.0, "pads": [(-2.3, 0, 1.6, 5.0), (2.3, 0, 1.6, 5.0)]},
    "L_SMD_10x10": {"width": 10.0, "height": 10.0, "pads": [(-4.0, 0, 2.5, 8.0), (4.0, 0, 2.5, 8.0)]},
    "D_SOD123": {"width": 2.7, "height": 1.6, "pads": [(-1.5, 0, 0.9, 1.0), (1.5, 0, 0.9, 1.0)]},
    "D_SMA": {"width": 4.5, "height": 2.6, "pads": [(-2.0, 0, 1.5, 1.8), (2.0, 0, 1.5, 1.8)]},
    "SOT-23-3": {"width": 3.0, "height": 1.4, "pads": [(-0.95, -1.0, 0.6, 0.7), (0.95, -1.0, 0.6, 0.7), (0.0, 1.0, 0.6, 0.7)]},
    "SOT-23-5": {"width": 3.0, "height": 1.6, "pads": [(-0.95, -1.2, 0.6, 0.7), (0.0, -1.2, 0.6, 0.7), (0.95, -1.2, 0.6, 0.7), (0.95, 1.2, 0.6, 0.7), (-0.95, 1.2, 0.6, 0.7)]},
    "SOT-23-6": {"width": 3.0, "height": 1.6, "pads": [(-0.95, -1.2, 0.6, 0.7), (0.0, -1.2, 0.6, 0.7), (0.95, -1.2, 0.6, 0.7), (0.95, 1.2, 0.6, 0.7), (0.0, 1.2, 0.6, 0.7), (-0.95, 1.2, 0.6, 0.7)]},
    "SOT-223": {"width": 6.5, "height": 3.5, "pads": [(-2.3, -3.1, 1.0, 1.8), (0.0, -3.1, 1.0, 1.8), (2.3, -3.1, 1.0, 1.8), (0.0, 3.1, 3.2, 1.8)]},
    "SOIC-8": {"width": 5.0, "height": 4.0, "pads": [
        (-1.905, -2.6, 0.6, 1.5), (-0.635, -2.6, 0.6, 1.5), (0.635, -2.6, 0.6, 1.5), (1.905, -2.6, 0.6, 1.5),
        (1.905, 2.6, 0.6, 1.5), (0.635, 2.6, 0.6, 1.5), (-0.635, 2.6, 0.6, 1.5), (-1.905, 2.6, 0.6, 1.5)
    ]},
    "QFN-16": {"width": 3.0, "height": 3.0, "pads": []},  # Populated dynamically
    "QFN-32": {"width": 5.0, "height": 5.0, "pads": []},
    "LQFP-48": {"width": 7.0, "height": 7.0, "pads": []},
    "USB_C_16P": {"width": 9.0, "height": 7.5, "pads": [(-3.2, -3.0, 0.4, 1.2), (3.2, -3.0, 0.4, 1.2)]},
    "CRYSTAL_3225": {"width": 3.2, "height": 2.5, "pads": [(-1.1, -0.8, 1.0, 0.8), (1.1, -0.8, 1.0, 0.8), (1.1, 0.8, 1.0, 0.8), (-1.1, 0.8, 1.0, 0.8)]},
    "CONN_HDR_1x4": {"width": 10.16, "height": 2.54, "pads": [(-3.81, 0, 1.6, 1.6), (-1.27, 0, 1.6, 1.6), (1.27, 0, 1.6, 1.6), (3.81, 0, 1.6, 1.6)]},
    "SW_TACT_SMD": {"width": 4.5, "height": 4.5, "pads": [(-2.0, -1.5, 1.0, 1.0), (2.0, -1.5, 1.0, 1.0), (-2.0, 1.5, 1.0, 1.0), (2.0, 1.5, 1.0, 1.0)]},
    "LED_0805": {"width": 2.0, "height": 1.25, "pads": [(-1.0, 0, 0.8, 1.3), (1.0, 0, 0.8, 1.3)]}
}


def create_two_pin_component(refdes: str, value: str, fp_name: str, pin1_name: str, pin2_name: str,
                             pin1_net: str, pin2_net: str, is_critical: bool = False, desc: str = "") -> Component:
    """Helper to instantiate common 2-terminal passives (R, L, C, Diode)."""
    fp = FOOTPRINT_LIBRARY.get(fp_name, FOOTPRINT_LIBRARY["R0805"])
    p1_info = fp["pads"][0]
    p2_info = fp["pads"][1]
    pins = [
        Pin(num="1", name=pin1_name, net=pin1_net, dx_mm=p1_info[0], dy_mm=p1_info[1], pad_w_mm=p1_info[2], pad_h_mm=p1_info[3]),
        Pin(num="2", name=pin2_name, net=pin2_net, dx_mm=p2_info[0], dy_mm=p2_info[1], pad_w_mm=p2_info[2], pad_h_mm=p2_info[3])
    ]
    return Component(
        refdes=refdes,
        value=value,
        footprint=fp_name,
        width_mm=fp["width"],
        height_mm=fp["height"],
        pins=pins,
        is_ic=False,
        is_critical_em=is_critical,
        description=desc
    )


class BaseTopology:
    """Abstract base class for all circuit topology generators."""

    def __init__(self, name: str):
        self.name = name

    def sample_parameters(self, rng: np.random.Generator, custom_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Sample electrical parameters for circuit variation."""
        raise NotImplementedError

    def build_circuit(self, circuit_id: str, params: Dict[str, Any]) -> CircuitSpec:
        """Construct Component, Net, and Pin hierarchy from parameters."""
        raise NotImplementedError
