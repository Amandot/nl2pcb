"""
Boost (Step-Up) DC-DC Converter Topology Generator.
Parametrizes Vin, Vout, Iout, and Fsw with boost design equations.
"""

from typing import Dict, Any, Optional
import numpy as np
from .base import (
    BaseTopology, CircuitSpec, Component, Pin, Net,
    FOOTPRINT_LIBRARY, create_two_pin_component
)


class BoostConverterTopology(BaseTopology):
    def __init__(self):
        super().__init__("boost")

    def sample_parameters(self, rng: np.random.Generator, custom_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ranges = custom_ranges or {}
        vin_range = ranges.get("vin_range", [2.7, 12.0])
        vout_range = ranges.get("vout_range", [5.0, 24.0])
        iout_range = ranges.get("iout_range", [0.2, 2.5])
        fsw_range = ranges.get("fsw_range", [400000, 1600000])

        vin = round(float(rng.uniform(vin_range[0], vin_range[1])), 1)
        min_vout = max(vout_range[0], vin * 1.25)
        max_vout = max(min_vout + 1.0, vout_range[1])
        vout = round(float(rng.uniform(min_vout, max_vout)), 2)

        iout = round(float(rng.uniform(iout_range[0], iout_range[1])), 2)
        fsw = int(rng.uniform(fsw_range[0], fsw_range[1]))

        # Duty cycle D = 1 - (Vin / Vout)
        duty = 1.0 - (vin / vout)
        i_in_avg = iout / (1.0 - duty)
        delta_il = 0.3 * i_in_avg

        # L = (Vin * D) / (fsw * delta_il)
        l_h = (vin * duty) / (fsw * delta_il)
        l_uh = round(l_h * 1e6, 1)
        std_l = [2.2, 3.3, 4.7, 6.8, 10.0, 15.0, 22.0, 33.0, 47.0]
        l_val = min(std_l, key=lambda x: abs(x - l_uh))

        # Cout = (Iout * D) / (fsw * delta_vout) with delta_vout ~ 0.015 * Vout
        delta_vout = 0.015 * vout
        cout_f = (iout * duty) / (fsw * delta_vout)
        cout_uf = max(10.0, min(100.0, round(cout_f * 1e6, 0)))

        # Feedback divider (Vref = 1.22V for typical MT3608 style boost)
        vref = 1.22
        r2_k = 10.0
        r1_k = round(r2_k * (vout / vref - 1.0), 2)

        return {
            "vin_v": vin,
            "vout_v": vout,
            "iout_a": iout,
            "fsw_hz": fsw,
            "duty_cycle": round(duty, 3),
            "inductor_uh": l_val,
            "cout_uf": cout_uf,
            "r1_kohm": r1_k,
            "r2_kohm": r2_k
        }

    def build_circuit(self, circuit_id: str, params: Dict[str, Any]) -> CircuitSpec:
        components = {}
        nets = {}

        # 1. Boost Controller / Converter IC (U1: SOT-23-6)
        # Pins: 1:SW, 2:GND, 3:FB, 4:EN, 5:IN, 6:NC/COMP
        fp_ic = FOOTPRINT_LIBRARY["SOT-23-6"]
        ic_pads = fp_ic["pads"]
        ic_pins = [
            Pin(num="1", name="SW", net="SW", dx_mm=ic_pads[0][0], dy_mm=ic_pads[0][1], pin_type="switch_node"),
            Pin(num="2", name="GND", net="GND", dx_mm=ic_pads[1][0], dy_mm=ic_pads[1][1], pin_type="power_in"),
            Pin(num="3", name="FB", net="FB", dx_mm=ic_pads[2][0], dy_mm=ic_pads[2][1], pin_type="sensitive"),
            Pin(num="4", name="EN", net="VIN", dx_mm=ic_pads[3][0], dy_mm=ic_pads[3][1], pin_type="input"),
            Pin(num="5", name="IN", net="VIN", dx_mm=ic_pads[4][0], dy_mm=ic_pads[4][1], pin_type="power_in"),
            Pin(num="6", name="FREQ", net="GND", dx_mm=ic_pads[5][0], dy_mm=ic_pads[5][1], pin_type="passive"),
        ]
        components["U1"] = Component(
            refdes="U1",
            value=f"BOOST_{params['fsw_hz']//1000}k",
            footprint="SOT-23-6",
            width_mm=fp_ic["width"],
            height_mm=fp_ic["height"],
            pins=ic_pins,
            is_ic=True,
            is_critical_em=True,
            description="Boost Converter IC"
        )

        # 2. Input filter caps
        components["CIN1"] = create_two_pin_component(
            "CIN1", "22uF", "C1206", "1", "2", "VIN", "GND", is_critical=True, desc="Bulk Input Capacitor"
        )
        components["CIN2"] = create_two_pin_component(
            "CIN2", "100nF", "C0603", "1", "2", "VIN", "GND", is_critical=True, desc="High-Freq Input Bypass"
        )

        # 3. Power Inductor (from VIN to SW)
        ind_fp = "L_SMD_6x6" if params["inductor_uh"] <= 15.0 else "L_SMD_10x10"
        components["L1"] = create_two_pin_component(
            "L1", f"{params['inductor_uh']}uH", ind_fp, "1", "2", "VIN", "SW", is_critical=True, desc="Boost Energy Storage Inductor"
        )

        # 4. Rectifier Diode (D1 from SW to VOUT) - High switching dI/dt loop!
        components["D1"] = create_two_pin_component(
            "D1", "SS34", "D_SMA", "A", "K", "SW", "VOUT", is_critical=True, desc="Schottky Rectifier Diode"
        )

        # 5. Output Capacitors (COUT1 bulk, COUT2 ceramic) - Crucial loop return to GND
        components["COUT1"] = create_two_pin_component(
            "COUT1", f"{params['cout_uf']}uF", "C1210", "1", "2", "VOUT", "GND", is_critical=True, desc="Bulk Output Cap"
        )
        components["COUT2"] = create_two_pin_component(
            "COUT2", "100nF", "C0603", "1", "2", "VOUT", "GND", is_critical=True, desc="HF Output Filter"
        )

        # 6. Feedback Divider
        components["RFB1"] = create_two_pin_component(
            "RFB1", f"{params['r1_kohm']}k", "R0603", "1", "2", "VOUT", "FB", is_critical=False, desc="Upper Feedback Resistor"
        )
        components["RFB2"] = create_two_pin_component(
            "RFB2", f"{params['r2_kohm']}k", "R0603", "1", "2", "FB", "GND", is_critical=False, desc="Lower Feedback Resistor"
        )

        # 7. Connectors
        components["J_IN"] = create_two_pin_component(
            "J_IN", "VIN_GND", "CONN_HDR_1x4", "1", "2", "VIN", "GND", is_critical=False, desc="Power Input Connector"
        )
        components["J_OUT"] = create_two_pin_component(
            "J_OUT", "VOUT_GND", "CONN_HDR_1x4", "1", "2", "VOUT", "GND", is_critical=False, desc="Power Output Connector"
        )

        # Nets
        nets["VIN"] = Net(name="VIN", net_type="power", is_high_current=True)
        nets["GND"] = Net(name="GND", net_type="gnd", is_high_current=True)
        nets["SW"] = Net(name="SW", net_type="switch", is_high_frequency=True, is_high_current=True)
        nets["VOUT"] = Net(name="VOUT", net_type="power", is_high_current=True, is_high_frequency=True)
        nets["FB"] = Net(name="FB", net_type="sensitive_analog", is_sensitive=True)

        for ref, comp in components.items():
            for p in comp.pins:
                if p.net in nets:
                    nets[p.net].pin_refs.append((ref, p.num))

        return CircuitSpec(
            circuit_id=circuit_id,
            topology="boost",
            params=params,
            components=components,
            nets=nets,
            board_width_mm=45.0,
            board_height_mm=35.0
        )
