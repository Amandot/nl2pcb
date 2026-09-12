"""
Microcontroller Minimal Dev Board Topology Generator (RP2040/STM32 style).
Includes high-frequency crystal oscillator loop, decoupling networks,
USB transceiver interfaces, and reset circuitry.
"""

from typing import Dict, Any, Optional
import numpy as np
from .base import (
    BaseTopology, CircuitSpec, Component, Pin, Net,
    FOOTPRINT_LIBRARY, create_two_pin_component
)


class MCUBoradTopology(BaseTopology):
    def __init__(self):
        super().__init__("mcu_board")

    def sample_parameters(self, rng: np.random.Generator, custom_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ranges = custom_ranges or {}
        freq_range = ranges.get("freq_range", [8000000, 48000000])
        std_freqs = [8000000, 12000000, 16000000, 24000000, 25000000, 48000000]
        osc_freq = int(rng.choice(std_freqs))
        vdd = round(float(rng.uniform(3.0, 3.6)), 2)

        # Crystal load capacitance: C_L = 12pF to 20pF -> C_ext = 2*(C_L - C_stray) ~ 15-22pF
        c_load_pf = int(rng.choice([12, 15, 18, 22]))

        return {
            "osc_freq_hz": osc_freq,
            "vdd_v": vdd,
            "c_load_pf": c_load_pf,
            "usb_speed": "FullSpeed_12Mbps" if osc_freq >= 12000000 else "LowSpeed",
            "gpio_count": 16
        }

    def build_circuit(self, circuit_id: str, params: Dict[str, Any]) -> CircuitSpec:
        components = {}
        nets = {}

        # 1. Main MCU IC (U1: QFN-32 5x5mm package)
        # Generate 32 perimeter pins around the 5x5mm QFN
        qfn_pins = []
        # 8 pins per side, pitch 0.5mm, pin span = 3.5mm
        # Bottom side: pins 1 to 8 (y = -2.4mm, x from -1.75 to +1.75)
        for i in range(8):
            x = -1.75 + i * 0.5
            p_num = str(i + 1)
            # Assign pin functions
            if p_num == "1": name, net, ptype = "VDD_1", "VDD", "power_in"
            elif p_num == "2": name, net, ptype = "GND_1", "GND", "power_in"
            elif p_num == "5": name, net, ptype = "OSC_IN", "OSC_IN", "switch_node"
            elif p_num == "6": name, net, ptype = "OSC_OUT", "OSC_OUT", "switch_node"
            else: name, net, ptype = f"GPIO_{p_num}", f"NET_GPIO_{p_num}", "passive"
            qfn_pins.append(Pin(num=p_num, name=name, net=net, dx_mm=x, dy_mm=-2.4, pad_w_mm=0.3, pad_h_mm=0.8, pin_type=ptype))

        # Right side: pins 9 to 16 (x = +2.4mm, y from -1.75 to +1.75)
        for i in range(8):
            y = -1.75 + i * 0.5
            p_num = str(9 + i)
            if p_num == "9": name, net, ptype = "VDD_2", "VDD", "power_in"
            elif p_num == "10": name, net, ptype = "GND_2", "GND", "power_in"
            elif p_num == "12": name, net, ptype = "USB_DP", "USB_DP", "signal"
            elif p_num == "13": name, net, ptype = "USB_DM", "USB_DM", "signal"
            else: name, net, ptype = f"GPIO_{p_num}", f"NET_GPIO_{p_num}", "passive"
            qfn_pins.append(Pin(num=p_num, name=name, net=net, dx_mm=2.4, dy_mm=y, pad_w_mm=0.8, pad_h_mm=0.3, pin_type=ptype))

        # Top side: pins 17 to 24 (y = +2.4mm, x from +1.75 down to -1.75)
        for i in range(8):
            x = 1.75 - i * 0.5
            p_num = str(17 + i)
            if p_num == "17": name, net, ptype = "VDD_3", "VDD", "power_in"
            elif p_num == "18": name, net, ptype = "GND_3", "GND", "power_in"
            elif p_num == "20": name, net, ptype = "NRST", "RESET", "sensitive"
            else: name, net, ptype = f"GPIO_{p_num}", f"NET_GPIO_{p_num}", "passive"
            qfn_pins.append(Pin(num=p_num, name=name, net=net, dx_mm=x, dy_mm=2.4, pad_w_mm=0.3, pad_h_mm=0.8, pin_type=ptype))

        # Left side: pins 25 to 32 (x = -2.4mm, y from +1.75 down to -1.75)
        for i in range(8):
            y = 1.75 - i * 0.5
            p_num = str(25 + i)
            if p_num == "25": name, net, ptype = "SWDIO", "SWDIO", "signal"
            elif p_num == "26": name, net, ptype = "SWCLK", "SWCLK", "clock"
            else: name, net, ptype = f"GPIO_{p_num}", f"NET_GPIO_{p_num}", "passive"
            qfn_pins.append(Pin(num=p_num, name=name, net=net, dx_mm=-2.4, dy_mm=y, pad_w_mm=0.8, pad_h_mm=0.3, pin_type=ptype))

        # Exposed thermal ground pad
        qfn_pins.append(Pin(num="33", name="EPAD", net="GND", dx_mm=0.0, dy_mm=0.0, pad_w_mm=3.2, pad_h_mm=3.2, pin_type="power_in"))

        components["U1"] = Component(
            refdes="U1",
            value=f"MCU_{params['osc_freq_hz']//1000000}MHz",
            footprint="QFN-32",
            width_mm=5.0,
            height_mm=5.0,
            pins=qfn_pins,
            is_ic=True,
            is_critical_em=True,
            description="32-bit ARM Cortex Microcontroller"
        )

        # 2. High-Speed Crystal Oscillator (Y1: 3.2x2.5mm SMD) - High EMI Radiation Loop!
        crys_fp = FOOTPRINT_LIBRARY["CRYSTAL_3225"]
        crys_pads = crys_fp["pads"]
        crys_pins = [
            Pin(num="1", name="OSC_IN", net="OSC_IN", dx_mm=crys_pads[0][0], dy_mm=crys_pads[0][1], pin_type="switch_node"),
            Pin(num="2", name="GND", net="GND", dx_mm=crys_pads[1][0], dy_mm=crys_pads[1][1], pin_type="power_in"),
            Pin(num="3", name="OSC_OUT", net="OSC_OUT", dx_mm=crys_pads[2][0], dy_mm=crys_pads[2][1], pin_type="switch_node"),
            Pin(num="4", name="GND", net="GND", dx_mm=crys_pads[3][0], dy_mm=crys_pads[3][1], pin_type="power_in"),
        ]
        components["Y1"] = Component(
            refdes="Y1",
            value=f"{params['osc_freq_hz']//1000000}MHz",
            footprint="CRYSTAL_3225",
            width_mm=crys_fp["width"],
            height_mm=crys_fp["height"],
            pins=crys_pins,
            is_ic=False,
            is_critical_em=True,
            description="High-Frequency Quartz Crystal Oscillator"
        )

        # 3. Crystal Load Capacitors (CL1, CL2) - Must form tight loop back to MCU GND!
        components["CL1"] = create_two_pin_component(
            "CL1", f"{params['c_load_pf']}pF", "C0402", "1", "2", "OSC_IN", "GND", is_critical=True, desc="Crystal Load Cap 1"
        )
        components["CL2"] = create_two_pin_component(
            "CL2", f"{params['c_load_pf']}pF", "C0402", "1", "2", "OSC_OUT", "GND", is_critical=True, desc="Crystal Load Cap 2"
        )

        # 4. Decoupling Capacitors (C_DEC1, C_DEC2, C_DEC3 close to VDD pins + Bulk C_BULK)
        components["C_DEC1"] = create_two_pin_component(
            "C_DEC1", "100nF", "C0402", "1", "2", "VDD", "GND", is_critical=True, desc="VDD1 HF Decoupling"
        )
        components["C_DEC2"] = create_two_pin_component(
            "C_DEC2", "100nF", "C0402", "1", "2", "VDD", "GND", is_critical=True, desc="VDD2 HF Decoupling"
        )
        components["C_DEC3"] = create_two_pin_component(
            "C_DEC3", "100nF", "C0402", "1", "2", "VDD", "GND", is_critical=True, desc="VDD3 HF Decoupling"
        )
        components["C_BULK"] = create_two_pin_component(
            "C_BULK", "4.7uF", "C0805", "1", "2", "VDD", "GND", is_critical=False, desc="Bulk Core Decoupling"
        )

        # 5. Reset Circuit (R_RST pullup, C_RST debounce, SW_RST button)
        components["R_RST"] = create_two_pin_component(
            "R_RST", "10k", "R0402", "1", "2", "VDD", "RESET", desc="NRST Pullup"
        )
        components["C_RST"] = create_two_pin_component(
            "C_RST", "100nF", "C0402", "1", "2", "RESET", "GND", desc="NRST Filter Cap"
        )
        components["SW_RST"] = create_two_pin_component(
            "SW_RST", "TACT_SW", "SW_TACT_SMD", "1", "2", "RESET", "GND", desc="Hardware Reset Pushbutton"
        )

        # 6. USB Interface & Termination
        components["R_USB_P"] = create_two_pin_component(
            "R_USB_P", "27R", "R0402", "1", "2", "USB_DP", "USB_CON_DP", desc="USB D+ Impedance Matching"
        )
        components["R_USB_M"] = create_two_pin_component(
            "R_USB_M", "27R", "R0402", "1", "2", "USB_DM", "USB_CON_DM", desc="USB D- Impedance Matching"
        )
        components["J_USB"] = create_two_pin_component(
            "J_USB", "TYPE-C", "USB_C_16P", "DP", "DM", "USB_CON_DP", "USB_CON_DM", desc="USB Type-C Receptacle"
        )

        # 7. Status LED & Current Limiting Resistor
        components["R_LED"] = create_two_pin_component(
            "R_LED", "1k", "R0603", "1", "2", "VDD", "LED_ANODE", desc="LED Limiting Resistor"
        )
        components["LED1"] = create_two_pin_component(
            "LED1", "GREEN", "LED_0805", "A", "K", "LED_ANODE", "GND", desc="Power Indicator LED"
        )

        # 8. Headers
        components["J_PWR"] = create_two_pin_component(
            "J_PWR", "3V3_GND", "CONN_HDR_1x4", "1", "2", "VDD", "GND", desc="Main Power Input"
        )

        # Nets
        nets["VDD"] = Net(name="VDD", net_type="power", is_high_current=False)
        nets["GND"] = Net(name="GND", net_type="gnd", is_high_current=True)
        nets["OSC_IN"] = Net(name="OSC_IN", net_type="clock", is_high_frequency=True, is_sensitive=True)
        nets["OSC_OUT"] = Net(name="OSC_OUT", net_type="clock", is_high_frequency=True, is_sensitive=True)
        nets["RESET"] = Net(name="RESET", net_type="sensitive_analog", is_sensitive=True)
        nets["USB_DP"] = Net(name="USB_DP", net_type="signal", is_high_frequency=True)
        nets["USB_DM"] = Net(name="USB_DM", net_type="signal", is_high_frequency=True)
        nets["USB_CON_DP"] = Net(name="USB_CON_DP", net_type="signal", is_high_frequency=True)
        nets["USB_CON_DM"] = Net(name="USB_CON_DM", net_type="signal", is_high_frequency=True)
        nets["LED_ANODE"] = Net(name="LED_ANODE", net_type="signal")

        for ref, comp in components.items():
            for p in comp.pins:
                if p.net in nets:
                    nets[p.net].pin_refs.append((ref, p.num))

        return CircuitSpec(
            circuit_id=circuit_id,
            topology="mcu_board",
            params=params,
            components=components,
            nets=nets,
            board_width_mm=48.0,
            board_height_mm=38.0
        )
