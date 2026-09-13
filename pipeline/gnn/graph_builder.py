"""
Circuit Graph Representation Builder for NL2PCB.
Extracts structured node and edge features from circuit netlists and PCB placements,
converting them into PyTorch Geometric Data representations.

Node Features (dim=24 base, dim=27 with layout):
  - Component type (10-dim one-hot): IC, RESISTOR, CAPACITOR, INDUCTOR, DIODE, CONNECTOR, CRYSTAL, SWITCH, LED, OTHER
  - Footprint geometry (4-dim): width_mm / 50.0, height_mm / 50.0, area_mm2 / 2500.0, aspect_ratio
  - Pin count (1-dim): num_pins / 30.0
  - Power / Signal role (9-dim): is_ic, is_critical_em, has_gnd, has_pwr, has_hf, has_sens, pwr_ratio, gnd_ratio, sens_ratio
  - [Optional Layout (3-dim)]: norm_x, norm_y, norm_rotation

Edge Features (dim=12):
  - Net type (5-dim multi-hot): power, ground, signal, switch_hf, sensitive_analog
  - Connection strength (2-dim): shared_nets_count / 10.0, shared_pins_count / 20.0
  - Electrical specs (5-dim): is_high_current, is_high_frequency, is_sensitive, est_current_norm, est_freq_norm
"""

import math
import copy
from typing import Dict, List, Tuple, Any, Optional, Union
from pathlib import Path
import json
import numpy as np
import torch
from torch_geometric.data import Data

# Component types recognized across topologies
COMPONENT_TYPES = [
    "IC",
    "RESISTOR",
    "CAPACITOR",
    "INDUCTOR",
    "DIODE",
    "CONNECTOR",
    "CRYSTAL",
    "SWITCH",
    "LED",
    "OTHER",
]
COMP_TYPE_MAP = {t: i for i, t in enumerate(COMPONENT_TYPES)}

# Net types recognized
NET_TYPES = [
    "power",
    "gnd",
    "signal",
    "switch",
    "sensitive_analog",
]
NET_TYPE_MAP = {t: i for i, t in enumerate(NET_TYPES)}


def infer_component_type(refdes: str, comp_dict: Dict[str, Any]) -> str:
    """Classifies component type from refdes prefix, footprint, and description."""
    ref_upper = refdes.upper()
    footprint = str(comp_dict.get("footprint", "")).upper()
    desc = str(comp_dict.get("description", "")).upper()
    is_ic = comp_dict.get("is_ic", False)

    if is_ic or ref_upper.startswith("U"):
        return "IC"
    elif ref_upper.startswith("R"):
        return "RESISTOR"
    elif ref_upper.startswith("C"):
        return "CAPACITOR"
    elif ref_upper.startswith("L"):
        return "INDUCTOR"
    elif ref_upper.startswith("D"):
        return "DIODE"
    elif ref_upper.startswith("J") or "CONN" in desc or "PIN" in desc:
        return "CONNECTOR"
    elif ref_upper.startswith("Y") or "CRYSTAL" in desc or "OSC" in desc:
        return "CRYSTAL"
    elif ref_upper.startswith("SW") or "BUTTON" in desc or "SWITCH" in desc:
        return "SWITCH"
    elif ref_upper.startswith("LED") or "LED" in desc:
        return "LED"
    return "OTHER"


def extract_node_features(
    refdes: str,
    comp: Dict[str, Any],
    layout_coords: Optional[Tuple[float, float, float]] = None,
    board_size: Tuple[float, float] = (50.0, 40.0)
) -> np.ndarray:
    """
    Extracts numerical feature vector for a single component node.
    Returns 1D float32 numpy array.
    """
    bw, bh = board_size
    bw = max(bw, 1.0)
    bh = max(bh, 1.0)

    # 1. Component type one-hot (10 dims)
    ctype = infer_component_type(refdes, comp)
    type_idx = COMP_TYPE_MAP.get(ctype, COMP_TYPE_MAP["OTHER"])
    type_one_hot = np.zeros(len(COMPONENT_TYPES), dtype=np.float32)
    type_one_hot[type_idx] = 1.0

    # 2. Footprint geometry (4 dims)
    w = float(comp.get("width_mm", 2.0))
    h = float(comp.get("height_mm", 2.0))
    area = w * h
    aspect_ratio = w / max(h, 0.1)
    aspect_log = float(np.tanh(np.log(max(aspect_ratio, 0.01))))
    geo_feats = np.array([
        min(w / 50.0, 1.0),
        min(h / 50.0, 1.0),
        min(area / 2500.0, 1.0),
        aspect_log
    ], dtype=np.float32)

    # 3. Pin count (1 dim)
    pins = comp.get("pins", [])
    num_pins = float(len(pins))
    pin_count_feat = np.array([min(num_pins / 30.0, 1.0)], dtype=np.float32)

    # 4. Power / signal role (9 dims)
    is_ic = 1.0 if comp.get("is_ic", False) or refdes.startswith("U") else 0.0
    is_crit = 1.0 if comp.get("is_critical_em", False) else 0.0

    has_gnd = 0.0
    has_pwr = 0.0
    has_hf = 0.0
    has_sens = 0.0
    pwr_pins = 0
    gnd_pins = 0
    sens_pins = 0

    for p in pins:
        ptype = str(p.get("pin_type", "")).lower()
        net = str(p.get("net", "")).upper()
        if "power" in ptype or net in ("VIN", "VOUT", "VDD", "VCC", "3V3", "5V", "VBUS"):
            has_pwr = 1.0
            pwr_pins += 1
        if "gnd" in ptype or net in ("GND", "0V", "VSS"):
            has_gnd = 1.0
            gnd_pins += 1
        if "switch" in ptype or net in ("SW", "BOOT", "OSC_IN", "OSC_OUT", "CLK"):
            has_hf = 1.0
        if "sensitive" in ptype or net in ("FB", "IN_POS", "IN_NEG", "RESET", "ADJ"):
            has_sens = 1.0
            sens_pins += 1

    total_pins = max(num_pins, 1.0)
    role_feats = np.array([
        is_ic,
        is_crit,
        has_gnd,
        has_pwr,
        has_hf,
        has_sens,
        float(pwr_pins / total_pins),
        float(gnd_pins / total_pins),
        float(sens_pins / total_pins)
    ], dtype=np.float32)

    base_feats = np.concatenate([type_one_hot, geo_feats, pin_count_feat, role_feats])

    # 5. Optional layout coordinates (3 dims: norm_x, norm_y, norm_rotation)
    if layout_coords is not None:
        lx, ly, lrot = layout_coords
        norm_x = np.clip(lx / bw, 0.0, 1.0)
        norm_y = np.clip(ly / bh, 0.0, 1.0)
        norm_rot = (float(lrot) % 360.0) / 360.0
        layout_feats = np.array([norm_x, norm_y, norm_rot], dtype=np.float32)
        return np.concatenate([base_feats, layout_feats])

    return base_feats


def extract_edge_features(
    shared_nets: List[Dict[str, Any]],
    comp_u: str,
    comp_v: str,
    circuit_params: Optional[Dict[str, Any]] = None
) -> np.ndarray:
    """
    Extracts numerical feature vector for an edge between comp_u and comp_v.
    Aggregates all nets connecting component u and component v.
    Returns 1D float32 numpy array (dim=12).
    """
    if circuit_params is None:
        circuit_params = {}

    # 1. Multi-hot net type (5 dims)
    net_type_flags = np.zeros(len(NET_TYPES), dtype=np.float32)
    has_high_current = 0.0
    has_high_freq = 0.0
    has_sensitive = 0.0
    shared_pins_count = 0

    est_iout = float(circuit_params.get("iout_a", 1.0))
    est_fsw = float(circuit_params.get("fsw_hz", 1e6))
    max_current = 0.0
    max_freq = 0.0

    for net in shared_nets:
        ntype = str(net.get("net_type", "signal")).lower()
        nname = str(net.get("name", "")).upper()

        if "power" in ntype or nname in ("VIN", "VOUT", "VDD", "VCC", "3V3", "5V", "VBUS"):
            net_type_flags[NET_TYPE_MAP["power"]] = 1.0
            max_current = max(max_current, est_iout)
        elif "gnd" in ntype or nname in ("GND", "0V", "VSS"):
            net_type_flags[NET_TYPE_MAP["gnd"]] = 1.0
            max_current = max(max_current, est_iout)
        elif "switch" in ntype or nname in ("SW", "BOOT", "OSC_IN", "OSC_OUT", "CLK"):
            net_type_flags[NET_TYPE_MAP["switch"]] = 1.0
            max_freq = max(max_freq, est_fsw)
            max_current = max(max_current, est_iout)
        elif "sensitive" in ntype or nname in ("FB", "IN_POS", "IN_NEG", "RESET", "ADJ"):
            net_type_flags[NET_TYPE_MAP["sensitive_analog"]] = 1.0
        else:
            net_type_flags[NET_TYPE_MAP["signal"]] = 1.0

        if net.get("is_high_current", False):
            has_high_current = 1.0
            max_current = max(max_current, est_iout)
        if net.get("is_high_frequency", False):
            has_high_freq = 1.0
            max_freq = max(max_freq, est_fsw)
        if net.get("is_sensitive", False):
            has_sensitive = 1.0

        # Count pin connections between u and v on this net
        pin_refs = net.get("pin_refs", [])
        u_pins = sum(1 for p in pin_refs if (p[0] if isinstance(p, (list, tuple)) else p) == comp_u)
        v_pins = sum(1 for p in pin_refs if (p[0] if isinstance(p, (list, tuple)) else p) == comp_v)
        shared_pins_count += (u_pins * v_pins)

    # 2. Connection strength (2 dims)
    num_shared_nets = float(len(shared_nets))
    strength_feats = np.array([
        min(num_shared_nets / 10.0, 1.0),
        min(float(shared_pins_count) / 20.0, 1.0)
    ], dtype=np.float32)

    # 3. Electrical parameters (5 dims)
    norm_current = min(max_current / 5.0, 1.0)
    norm_freq = min(math.log10(max(max_freq, 1.0)) / 9.0, 1.0)  # Up to 1 GHz log normalized

    electrical_feats = np.array([
        has_high_current,
        has_high_freq,
        has_sensitive,
        norm_current,
        norm_freq
    ], dtype=np.float32)

    return np.concatenate([net_type_flags, strength_feats, electrical_feats])


def circuit_to_graph(
    circuit_data: Union[Dict[str, Any], Any],
    layout: Optional[Dict[str, Dict[str, float]]] = None,
    include_layout_in_x: bool = False
) -> Data:
    """
    Converts a CircuitSpec or circuit JSON dict into a PyTorch Geometric Data object.

    Args:
        circuit_data: Circuit dictionary or CircuitSpec instance.
        layout: Optional candidate layout mapping refdes -> {"x": float, "y": float, "rotation": float}.
                If layout is None, checks if circuit_data components already have x, y attributes.
        include_layout_in_x: If True, appends [norm_x, norm_y, norm_rot] to node features x.

    Returns:
        torch_geometric.data.Data with:
            - x: [num_nodes, node_feat_dim] (24 base, or 27 with layout)
            - edge_index: [2, num_edges] (bidirectional)
            - edge_attr: [num_edges, edge_feat_dim] (12 dims)
            - pos: [num_nodes, 2] (normalized [0, 1] relative coordinates if layout exists)
            - refdes_list: List[str] of component identifiers
            - board_size: [board_width_mm, board_height_mm]
            - component_sizes: [num_nodes, 2] (width_mm, height_mm)
    """
    if hasattr(circuit_data, "to_dict"):
        data = circuit_data.to_dict()
    elif isinstance(circuit_data, dict):
        data = copy.deepcopy(circuit_data)
    elif isinstance(circuit_data, (str, Path)):
        with open(circuit_data, "r") as f:
            data = json.load(f)
    else:
        raise ValueError(f"Unsupported circuit_data type: {type(circuit_data)}")

    components_dict = data.get("components", {})
    nets_dict = data.get("nets", {})
    params = data.get("params", {})
    bw = float(data.get("board_width_mm", 50.0))
    bh = float(data.get("board_height_mm", 40.0))
    board_size = (bw, bh)

    refdes_list = sorted(list(components_dict.keys()))
    node_map = {ref: idx for idx, ref in enumerate(refdes_list)}
    num_nodes = len(refdes_list)

    # 1. Extract layout coordinates if provided or stored in components
    coords_dict = {}
    if layout is not None:
        for ref in refdes_list:
            if ref in layout:
                coords_dict[ref] = (
                    float(layout[ref].get("x", 0.0)),
                    float(layout[ref].get("y", 0.0)),
                    float(layout[ref].get("rotation", 0.0))
                )
    else:
        for ref in refdes_list:
            c = components_dict[ref]
            if "x" in c and "y" in c and (c.get("x", 0.0) != 0.0 or c.get("y", 0.0) != 0.0):
                coords_dict[ref] = (
                    float(c.get("x", 0.0)),
                    float(c.get("y", 0.0)),
                    float(c.get("rotation", 0.0))
                )

    has_valid_layout = len(coords_dict) == num_nodes

    # 2. Build Node Features
    node_features = []
    comp_sizes = []
    norm_positions = []

    for ref in refdes_list:
        comp = components_dict[ref]
        coords = None
        if include_layout_in_x:
            coords = coords_dict.get(ref, (0.5 * bw, 0.5 * bh, 0.0))
        feat = extract_node_features(ref, comp, layout_coords=coords, board_size=board_size)
        node_features.append(feat)

        w = float(comp.get("width_mm", 2.0))
        h = float(comp.get("height_mm", 2.0))
        comp_sizes.append([w, h])

        if has_valid_layout and ref in coords_dict:
            lx, ly, _ = coords_dict[ref]
            norm_positions.append([np.clip(lx / bw, 0.0, 1.0), np.clip(ly / bh, 0.0, 1.0)])
        else:
            norm_positions.append([0.5, 0.5])

    x = torch.tensor(np.array(node_features), dtype=torch.float32)
    pos = torch.tensor(np.array(norm_positions), dtype=torch.float32)
    comp_sizes_t = torch.tensor(np.array(comp_sizes), dtype=torch.float32)

    # 3. Build Edges from Nets
    # Map component pairs (u, v) with u < v to shared nets
    pair_shared_nets: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}

    for net_name, net_info in nets_dict.items():
        pin_refs = net_info.get("pin_refs", [])
        # Get unique component indices connected to this net
        connected_comp_indices = set()
        for p in pin_refs:
            ref = p[0] if isinstance(p, (list, tuple)) else p
            if ref in node_map:
                connected_comp_indices.add(node_map[ref])

        connected_list = sorted(list(connected_comp_indices))
        # Form clique edges between all pairs in the net
        for i in range(len(connected_list)):
            for j in range(i + 1, len(connected_list)):
                u, v = connected_list[i], connected_list[j]
                pair = (u, v)
                if pair not in pair_shared_nets:
                    pair_shared_nets[pair] = []
                net_copy = dict(net_info)
                net_copy["name"] = net_name
                pair_shared_nets[pair].append(net_copy)

    # Convert pairs to bidirectional edge_index and edge_attr
    src_list, dst_list, edge_attrs = [], [], []

    for (u, v), shared_nets in pair_shared_nets.items():
        ref_u = refdes_list[u]
        ref_v = refdes_list[v]
        e_feat = extract_edge_features(shared_nets, ref_u, ref_v, circuit_params=params)

        # u -> v
        src_list.append(u)
        dst_list.append(v)
        edge_attrs.append(e_feat)

        # v -> u
        src_list.append(v)
        dst_list.append(u)
        edge_attrs.append(e_feat)

    # Fallback if no edges exist in a trivial netlist
    if len(src_list) == 0:
        for i in range(num_nodes):
            src_list.append(i)
            dst_list.append(i)
            edge_attrs.append(np.zeros(12, dtype=np.float32))

    edge_index = torch.tensor([src_list, dst_list], dtype=torch.long)
    edge_attr = torch.tensor(np.array(edge_attrs), dtype=torch.float32)

    graph_data = Data(
        x=x,
        edge_index=edge_index,
        edge_attr=edge_attr,
        pos=pos,
    )
    # Custom metadata attributes
    graph_data.refdes_list = refdes_list
    graph_data.board_size = torch.tensor([bw, bh], dtype=torch.float32)
    graph_data.component_sizes = comp_sizes_t
    graph_data.circuit_id = data.get("circuit_id", "unknown")
    graph_data.topology = data.get("topology", "unknown")

    return graph_data
