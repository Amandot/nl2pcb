"""
Synchronous / Non-synchronous Buck DC-DC Converter Topology Generator.
Parametrizes Vin, Vout, Iout, and Fsw with real electrical design equations.
"""

from typing import Dict, Any, Optional
import numpy as np
from .base import (
    BaseTopology, CircuitSpec, Component, Pin, Net,
    FOOTPRINT_LIBRARY, create_two_pin_component
)


class BuckConverterTopology(BaseTopology):
    def __init__(self):
        super().__init__("buck")

    def sample_parameters(self, rng: np.random.Generator, custom_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ranges = custom_ranges or {}
        vin_range = ranges.get("vin_range", [4.5, 24.0])
        vout_range = ranges.get("vout_range", [1.2, 5.0])
        iout_range = ranges.get("iout_range", [0.5, 4.0])
        fsw_range = ranges.get("fsw_range", [300000, 2200000])

        vin = round(float(rng.uniform(vin_range[0], vin_range[1])), 1)
        # Ensure Vout is safely below Vin
        max_vout = min(vout_range[1], vin * 0.75)
        min_vout = min(vout_range[0], max_vout * 0.5)
        vout = round(float(rng.uniform(min_vout, max_vout)), 2)

        iout = round(float(rng.uniform(iout_range[0], iout_range[1])), 2)
        fsw = int(rng.uniform(fsw_range[0], fsw_range[1]))

        # Calculate electrical components
        duty = vout / vin
        delta_il = max(0.2 * iout, 0.3 * iout)  # 30% ripple
        # L = (Vin - Vout) * duty / (fsw * delta_il)
        l_h = ((vin - vout) * duty) / (fsw * delta_il)
        l_uh = round(l_h * 1e6, 1)
        # Standardize inductor value
        std_l = [1.0, 1.5, 2.2, 3.3, 4.7, 6.8, 10.0, 15.0, 22.0, 33.0, 47.0]
        l_val = min(std_l, key=lambda x: abs(x - l_uh))

        # Cout = delta_il / (8 * fsw * delta_vout) with delta_vout ~ 0.01 * Vout
        delta_vout = 0.02 * vout
        cout_f = delta_il / (8 * fsw * delta_vout)
        cout_uf = max(10.0, min(100.0, round(cout_f * 1e6, 0)))

        # Feedback divider (Vref = 0.8V)
        vref = 0.8
        r2_k = 10.0
        r1_k = round(r2_k * (vout / vref - 1.0), 2)
        if r1_k < 0.1:
            r1_k = 0.0

        return {
            "vin_v": vin,
            "vout_v": vout,
            "iout_a": iout,
            "fsw_hz": fsw,
            "duty_cycle": round(duty, 3),
            "inductor_uh": l_val,
            "cout_uf": cout_uf,
            "r1_kohm": r1_k,
            "r2_kohm": r2_k,
            "c_boot_nf": 100
        }

    def build_circuit(self, circuit_id: str, params: Dict[str, Any]) -> CircuitSpec:
        components = {}
        nets = {}

        # 1. Controller IC (U1: SOT-23-6)
        # Pins: 1:BOOT, 2:GND, 3:FB, 4:EN, 5:VIN, 6:SW
        fp_ic = FOOTPRINT_LIBRARY["SOT-23-6"]
        ic_pads = fp_ic["pads"]
        ic_pins = [
            Pin(num="1", name="BOOT", net="BOOT", dx_mm=ic_pads[0][0], dy_mm=ic_pads[0][1], pin_type="switch_node"),
            Pin(num="2", name="GND", net="GND", dx_mm=ic_pads[1][0], dy_mm=ic_pads[1][1], pin_type="power_in"),
            Pin(num="3", name="FB", net="FB", dx_mm=ic_pads[2][0], dy_mm=ic_pads[2][1], pin_type="sensitive"),
            Pin(num="4", name="EN", net="VIN", dx_mm=ic_pads[3][0], dy_mm=ic_pads[3][1], pin_type="input"),
            Pin(num="5", name="VIN", net="VIN", dx_mm=ic_pads[4][0], dy_mm=ic_pads[4][1], pin_type="power_in"),
            Pin(num="6", name="SW", net="SW", dx_mm=ic_pads[5][0], dy_mm=ic_pads[5][1], pin_type="switch_node"),
        ]
        components["U1"] = Component(
            refdes="U1",
            value=f"BUCK_{params['fsw_hz']//1000}k",
            footprint="SOT-23-6",
            width_mm=fp_ic["width"],
            height_mm=fp_ic["height"],
            pins=ic_pins,
            is_ic=True,
            is_critical_em=True,
            description="Buck Switcher IC"
        )

        # 2. Input Capacitors (CIN1 bulk 10uF, CIN2 HF 0.1uF)
        components["CIN1"] = create_two_pin_component(
            "CIN1", "10uF", "C1206", "1", "2", "VIN", "GND", is_critical=True, desc="Bulk Input Decoupling"
        )
        components["CIN2"] = create_two_pin_component(
            "CIN2", "100nF", "C0603", "1", "2", "VIN", "GND", is_critical=True, desc="High-Freq Bypass Cap"
        )

        # 3. Inductor (L1) - Critical EMI radiator
        ind_fp = "L_SMD_6x6" if params["inductor_uh"] <= 15.0 else "L_SMD_10x10"
        components["L1"] = create_two_pin_component(
            "L1", f"{params['inductor_uh']}uH", ind_fp, "1", "2", "SW", "VOUT", is_critical=True, desc="Power Inductor"
        )

        # 4. Bootstrap Capacitor (CBOOT between SW and BOOT)
        components["CBOOT"] = create_two_pin_component(
            "CBOOT", "100nF", "C0402", "1", "2", "SW", "BOOT", is_critical=True, desc="Bootstrap Floating Cap"
        )

        # 5. Freewheeling Diode (D1) - Catch diode for non-sync or catch protection
        components["D1"] = create_two_pin_component(
            "D1", "B340A", "D_SMA", "A", "K", "GND", "SW", is_critical=True, desc="Schottky Catch Diode"
        )

        # 6. Output Capacitors (COUT1 bulk, COUT2 ceramic)
        components["COUT1"] = create_two_pin_component(
            "COUT1", f"{params['cout_uf']}uF", "C1206", "1", "2", "VOUT", "GND", is_critical=False, desc="Output Filter Cap"
        )
        components["COUT2"] = create_two_pin_component(
            "COUT2", "100nF", "C0603", "1", "2", "VOUT", "GND", is_critical=False, desc="Output HF Filter"
        )

        # 7. Feedback Resistors (RFB1 and RFB2) - Sensitive analog node
        components["RFB1"] = create_two_pin_component(
            "RFB1", f"{params['r1_kohm']}k", "R0603", "1", "2", "VOUT", "FB", is_critical=False, desc="Upper FB Resistor"
        )
        components["RFB2"] = create_two_pin_component(
            "RFB2", f"{params['r2_kohm']}k", "R0603", "1", "2", "FB", "GND", is_critical=False, desc="Lower FB Resistor"
        )

        # 8. Connectors
        components["J_IN"] = create_two_pin_component(
            "J_IN", "VIN_GND", "CONN_HDR_1x4", "1", "2", "VIN", "GND", is_critical=False, desc="Power Input Connector"
        )
        components["J_OUT"] = create_two_pin_component(
            "J_OUT", "VOUT_GND", "CONN_HDR_1x4", "1", "2", "VOUT", "GND", is_critical=False, desc="Power Output Connector"
        )

        # Build Nets with EMI / crosstalk characteristics
        nets["VIN"] = Net(name="VIN", net_type="power", is_high_current=True, is_high_frequency=True)
        nets["GND"] = Net(name="GND", net_type="gnd", is_high_current=True)
        nets["SW"] = Net(name="SW", net_type="switch", is_high_frequency=True, is_high_current=True)
        nets["BOOT"] = Net(name="BOOT", net_type="switch", is_high_frequency=True)
        nets["VOUT"] = Net(name="VOUT", net_type="power", is_high_current=True)
        nets["FB"] = Net(name="FB", net_type="sensitive_analog", is_sensitive=True)

        for ref, comp in components.items():
            for p in comp.pins:
                if p.net in nets:
                    nets[p.net].pin_refs.append((ref, p.num))

        return CircuitSpec(
            circuit_id=circuit_id,
            topology="buck",
            params=params,
            components=components,
            nets=nets,
            board_width_mm=45.0,
            board_height_mm=35.0
        )
