"""
Active 2nd-Order Sallen-Key Op-Amp Filter Topology Generator.
Parametrizes cutoff frequency, passband gain, and Q-factor with sensitive high-Z nodes.
"""

from typing import Dict, Any, Optional
import numpy as np
from .base import (
    BaseTopology, CircuitSpec, Component, Pin, Net,
    FOOTPRINT_LIBRARY, create_two_pin_component
)


class OpAmpFilterTopology(BaseTopology):
    def __init__(self):
        super().__init__("opamp_filter")

    def sample_parameters(self, rng: np.random.Generator, custom_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ranges = custom_ranges or {}
        cutoff_range = ranges.get("cutoff_range", [1000, 100000])
        gain_range = ranges.get("gain_range", [1.0, 10.0])
        q_range = ranges.get("q_range", [0.5, 1.5])

        fc = int(rng.uniform(cutoff_range[0], cutoff_range[1]))
        gain = round(float(rng.uniform(gain_range[0], gain_range[1])), 2)
        q = round(float(rng.uniform(q_range[0], q_range[1])), 2)

        # Standard Sallen-Key low-pass filter component calculations:
        # Let C1 = C2 = C
        std_caps_nf = [0.47, 1.0, 2.2, 4.7, 10.0, 22.0, 47.0]
        # rough estimate for C: R ~ 10k, C = 1 / (2*pi*fc*R)
        c_approx_nf = (1.0 / (2.0 * np.pi * fc * 10000.0)) * 1e9
        c_val_nf = min(std_caps_nf, key=lambda x: abs(x - c_approx_nf))
        c_f = c_val_nf * 1e-9

        # For equal component values or tuned R1, R2:
        # fc = 1 / (2*pi*sqrt(R1*R2*C1*C2))
        r_ohm = 1.0 / (2.0 * np.pi * fc * c_f)
        r1_k = round((r_ohm / 1000.0), 2)
        r2_k = r1_k

        # Gain setting: K = 1 + Rf / Rg (for K > 1)
        if gain > 1.05:
            rg_k = 10.0
            rf_k = round(rg_k * (gain - 1.0), 2)
        else:
            rf_k = 0.0
            rg_k = 0.0

        return {
            "cutoff_freq_hz": fc,
            "gain": gain,
            "q_factor": q,
            "c1_nf": c_val_nf,
            "c2_nf": c_val_nf,
            "r1_kohm": r1_k,
            "r2_kohm": r2_k,
            "rf_kohm": rf_k,
            "rg_kohm": rg_k,
            "vcc_v": 5.0
        }

    def build_circuit(self, circuit_id: str, params: Dict[str, Any]) -> CircuitSpec:
        components = {}
        nets = {}

        # 1. Operational Amplifier IC (U1: SOIC-8 standard single op-amp e.g. OPA340)
        # Pins: 1:NC, 2:IN-, 3:IN+, 4:GND(V-), 5:NC, 6:OUT, 7:VCC(V+), 8:NC
        fp_ic = FOOTPRINT_LIBRARY["SOIC-8"]
        pads = fp_ic["pads"]
        pins = [
            Pin(num="1", name="NC1", net="", dx_mm=pads[0][0], dy_mm=pads[0][1], pin_type="passive"),
            Pin(num="2", name="IN-", net="IN_NEG", dx_mm=pads[1][0], dy_mm=pads[1][1], pin_type="sensitive"),
            Pin(num="3", name="IN+", net="IN_POS", dx_mm=pads[2][0], dy_mm=pads[2][1], pin_type="sensitive"),
            Pin(num="4", name="GND", net="GND", dx_mm=pads[3][0], dy_mm=pads[3][1], pin_type="power_in"),
            Pin(num="5", name="NC2", net="", dx_mm=pads[4][0], dy_mm=pads[4][1], pin_type="passive"),
            Pin(num="6", name="OUT", net="SIG_OUT", dx_mm=pads[5][0], dy_mm=pads[5][1], pin_type="output"),
            Pin(num="7", name="VCC", net="VCC", dx_mm=pads[6][0], dy_mm=pads[6][1], pin_type="power_in"),
            Pin(num="8", name="NC3", net="", dx_mm=pads[7][0], dy_mm=pads[7][1], pin_type="passive"),
        ]
        components["U1"] = Component(
            refdes="U1",
            value="OPA340",
            footprint="SOIC-8",
            width_mm=fp_ic["width"],
            height_mm=fp_ic["height"],
            pins=pins,
            is_ic=True,
            is_critical_em=False,
            description="Precision Low-Noise Operational Amplifier"
        )

        # 2. Filter Resistors
        # R1 from SIG_IN to FILT_NODE
        components["R1"] = create_two_pin_component(
            "R1", f"{params['r1_kohm']}k", "R0603", "1", "2", "SIG_IN", "FILT_NODE", desc="Input Stage Filter Resistor"
        )
        # R2 from FILT_NODE to IN_POS
        components["R2"] = create_two_pin_component(
            "R2", f"{params['r2_kohm']}k", "R0603", "1", "2", "FILT_NODE", "IN_POS", desc="Second Stage Filter Resistor"
        )

        # 3. Filter Capacitors
        # C1 from FILT_NODE to SIG_OUT (positive feedback low-pass)
        components["C1"] = create_two_pin_component(
            "C1", f"{params['c1_nf']}nF", "C0603", "1", "2", "FILT_NODE", "SIG_OUT", desc="Sallen-Key Feedback Cap"
        )
        # C2 from IN_POS to GND
        components["C2"] = create_two_pin_component(
            "C2", f"{params['c2_nf']}nF", "C0603", "1", "2", "IN_POS", "GND", desc="Filter Shunt Cap"
        )

        # 4. Gain Feedback Network
        if params["gain"] > 1.05:
            # RF from SIG_OUT to IN_NEG
            components["RF"] = create_two_pin_component(
                "RF", f"{params['rf_kohm']}k", "R0603", "1", "2", "SIG_OUT", "IN_NEG", desc="Gain Feedback Resistor"
            )
            # RG from IN_NEG to GND
            components["RG"] = create_two_pin_component(
                "RG", f"{params['rg_kohm']}k", "R0603", "1", "2", "IN_NEG", "GND", desc="Gain Ground Resistor"
            )
        else:
            # Voltage follower unity gain (direct tie from OUT to IN_NEG)
            components["RF"] = create_two_pin_component(
                "RF", "0R", "R0402", "1", "2", "SIG_OUT", "IN_NEG", desc="Unity Gain Jumper"
            )

        # 5. Power Supply Decoupling
        components["C_DEC"] = create_two_pin_component(
            "C_DEC", "100nF", "C0603", "1", "2", "VCC", "GND", is_critical=True, desc="VCC Decoupling Capacitor"
        )

        # 6. Signal and Power Connectors
        components["J_IN"] = create_two_pin_component(
            "J_IN", "SIG_IN", "CONN_HDR_1x4", "1", "2", "SIG_IN", "GND", desc="Analog Signal Input"
        )
        components["J_OUT"] = create_two_pin_component(
            "J_OUT", "SIG_OUT", "CONN_HDR_1x4", "1", "2", "SIG_OUT", "GND", desc="Filtered Signal Output"
        )
        components["J_PWR"] = create_two_pin_component(
            "J_PWR", "VCC_GND", "CONN_HDR_1x4", "1", "2", "VCC", "GND", desc="Power Supply Rails"
        )

        # Nets
        nets["SIG_IN"] = Net(name="SIG_IN", net_type="signal")
        nets["FILT_NODE"] = Net(name="FILT_NODE", net_type="sensitive_analog", is_sensitive=True)
        nets["IN_POS"] = Net(name="IN_POS", net_type="sensitive_analog", is_sensitive=True)
        nets["IN_NEG"] = Net(name="IN_NEG", net_type="sensitive_analog", is_sensitive=True)
        nets["SIG_OUT"] = Net(name="SIG_OUT", net_type="signal")
        nets["VCC"] = Net(name="VCC", net_type="power")
        nets["GND"] = Net(name="GND", net_type="gnd")

        for ref, comp in components.items():
            for p in comp.pins:
                if p.net in nets:
                    nets[p.net].pin_refs.append((ref, p.num))

        return CircuitSpec(
            circuit_id=circuit_id,
            topology="opamp_filter",
            params=params,
            components=components,
            nets=nets,
            board_width_mm=42.0,
            board_height_mm=32.0
        )
