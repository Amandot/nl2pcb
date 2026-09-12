"""
Low-Dropout (LDO) Linear Regulator Topology Generator.
Parametrizes Vin, Vout, Iout, and dropout margins with thermal loss calculations.
"""

from typing import Dict, Any, Optional
import numpy as np
from .base import (
    BaseTopology, CircuitSpec, Component, Pin, Net,
    FOOTPRINT_LIBRARY, create_two_pin_component
)


class LDOTopology(BaseTopology):
    def __init__(self):
        super().__init__("ldo")

    def sample_parameters(self, rng: np.random.Generator, custom_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ranges = custom_ranges or {}
        vin_range = ranges.get("vin_range", [2.5, 12.0])
        vout_range = ranges.get("vout_range", [1.2, 5.0])
        iout_range = ranges.get("iout_range", [0.1, 1.5])
        vdrop_min = ranges.get("vdrop_min", 0.3)

        vin = round(float(rng.uniform(vin_range[0], vin_range[1])), 1)
        max_vout = min(vout_range[1], vin - vdrop_min)
        min_vout = min(vout_range[0], max_vout * 0.5)
        vout = round(float(rng.uniform(min_vout, max_vout)), 2)

        iout = round(float(rng.uniform(iout_range[0], iout_range[1])), 2)
        power_loss = round((vin - vout) * iout, 2)

        is_adjustable = bool(rng.choice([True, False]))
        vref = 1.25
        r1_k = 0.0
        r2_k = 0.0
        if is_adjustable and vout > vref:
            r1_k = 1.0
            r2_k = round(r1_k * (vout / vref - 1.0), 2)

        return {
            "vin_v": vin,
            "vout_v": vout,
            "iout_a": iout,
            "vdrop_v": round(vin - vout, 2),
            "power_loss_w": power_loss,
            "is_adjustable": is_adjustable,
            "r1_kohm": r1_k,
            "r2_kohm": r2_k
        }

    def build_circuit(self, circuit_id: str, params: Dict[str, Any]) -> CircuitSpec:
        components = {}
        nets = {}

        # 1. LDO IC (U1: SOT-223 for higher power or SOT-23-5)
        fp_name = "SOT-223" if params["power_loss_w"] > 0.6 else "SOT-23-5"
        fp_info = FOOTPRINT_LIBRARY[fp_name]

        if fp_name == "SOT-223":
            # 1:ADJ/GND, 2:VOUT, 3:VIN, 4(tab):VOUT
            pads = fp_info["pads"]
            pins = [
                Pin(num="1", name="ADJ/GND", net="GND" if not params["is_adjustable"] else "ADJ", dx_mm=pads[0][0], dy_mm=pads[0][1], pin_type="passive"),
                Pin(num="2", name="VOUT", net="VOUT", dx_mm=pads[1][0], dy_mm=pads[1][1], pin_type="power_out"),
                Pin(num="3", name="VIN", net="VIN", dx_mm=pads[2][0], dy_mm=pads[2][1], pin_type="power_in"),
                Pin(num="4", name="TAB", net="VOUT", dx_mm=pads[3][0], dy_mm=pads[3][1], pad_w_mm=pads[3][2], pad_h_mm=pads[3][3], pin_type="power_out"),
            ]
        else:
            pads = fp_info["pads"]
            pins = [
                Pin(num="1", name="VIN", net="VIN", dx_mm=pads[0][0], dy_mm=pads[0][1], pin_type="power_in"),
                Pin(num="2", name="GND", net="GND", dx_mm=pads[1][0], dy_mm=pads[1][1], pin_type="power_in"),
                Pin(num="3", name="EN", net="VIN", dx_mm=pads[2][0], dy_mm=pads[2][1], pin_type="input"),
                Pin(num="4", name="ADJ", net="GND" if not params["is_adjustable"] else "ADJ", dx_mm=pads[3][0], dy_mm=pads[3][1], pin_type="passive"),
                Pin(num="5", name="VOUT", net="VOUT", dx_mm=pads[4][0], dy_mm=pads[4][1], pin_type="power_out"),
            ]

        components["U1"] = Component(
            refdes="U1",
            value=f"LDO_{params['vout_v']}V",
            footprint=fp_name,
            width_mm=fp_info["width"],
            height_mm=fp_info["height"],
            pins=pins,
            is_ic=True,
            is_critical_em=False,
            description="Low-Dropout Linear Regulator"
        )

        # 2. Input Capacitors
        components["CIN1"] = create_two_pin_component(
            "CIN1", "10uF", "C0805", "1", "2", "VIN", "GND", is_critical=False, desc="Input Bulk Cap"
        )
        components["CIN2"] = create_two_pin_component(
            "CIN2", "100nF", "C0603", "1", "2", "VIN", "GND", is_critical=False, desc="Input HF Bypass"
        )

        # 3. Output Capacitors (stability depends on output cap ESR and proximity)
        components["COUT1"] = create_two_pin_component(
            "COUT1", "10uF", "C0805", "1", "2", "VOUT", "GND", is_critical=False, desc="Output Stability Cap"
        )
        components["COUT2"] = create_two_pin_component(
            "COUT2", "100nF", "C0603", "1", "2", "VOUT", "GND", is_critical=False, desc="Output HF Filter"
        )

        # 4. Adjustment Resistors if adjustable
        if params["is_adjustable"]:
            components["R1"] = create_two_pin_component(
                "R1", f"{params['r1_kohm']}k", "R0603", "1", "2", "VOUT", "ADJ", is_critical=False, desc="Upper Adjust Resistor"
            )
            components["R2"] = create_two_pin_component(
                "R2", f"{params['r2_kohm']}k", "R0603", "1", "2", "ADJ", "GND", is_critical=False, desc="Lower Adjust Resistor"
            )

        # 5. Connectors
        components["J_IN"] = create_two_pin_component(
            "J_IN", "VIN_GND", "CONN_HDR_1x4", "1", "2", "VIN", "GND", is_critical=False, desc="Power Input"
        )
        components["J_OUT"] = create_two_pin_component(
            "J_OUT", "VOUT_GND", "CONN_HDR_1x4", "1", "2", "VOUT", "GND", is_critical=False, desc="Power Output"
        )

        # Nets
        nets["VIN"] = Net(name="VIN", net_type="power", is_high_current=True)
        nets["GND"] = Net(name="GND", net_type="gnd", is_high_current=True)
        nets["VOUT"] = Net(name="VOUT", net_type="power", is_high_current=True)
        if params["is_adjustable"]:
            nets["ADJ"] = Net(name="ADJ", net_type="sensitive_analog", is_sensitive=True)

        for ref, comp in components.items():
            for p in comp.pins:
                if p.net in nets:
                    nets[p.net].pin_refs.append((ref, p.num))

        return CircuitSpec(
            circuit_id=circuit_id,
            topology="ldo",
            params=params,
            components=components,
            nets=nets,
            board_width_mm=40.0,
            board_height_mm=30.0
        )
