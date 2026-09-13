"""
PyTorch Geometric GNN Models for PCB Placement (Phase 4).
Implements GraphSAGE and GAT architectures for:
  1. Placement Proposer: Predicts optimal relative component coordinates (x, y, rot) in [0, 1]
  2. Placement Quality Scorer: Fast surrogate scoring function predicting placement quality in [0, 100]

Optimized for ultra-fast sub-millisecond CPU inference inside NSGA-II loops.
"""

from typing import Dict, List, Tuple, Any, Optional, Union
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.data import Data, Batch
from torch_geometric.nn import SAGEConv, GATv2Conv, global_mean_pool, global_max_pool


class EdgeConditionedSAGEConv(nn.Module):
    """
    GraphSAGE convolution with edge feature modulation.
    Projects edge features (net type, current, frequency) and blends them
    into neighbor message aggregation.
    """
    def __init__(self, in_channels: int, out_channels: int, edge_channels: int):
        super().__init__()
        self.sage = SAGEConv(in_channels, out_channels)
        self.edge_proj = nn.Linear(edge_channels, out_channels)
        self.norm = nn.LayerNorm(out_channels)
        self.act = nn.LeakyReLU(0.2)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor, edge_attr: torch.Tensor) -> torch.Tensor:
        out = self.sage(x, edge_index)
        if edge_attr is not None and edge_attr.size(0) == edge_index.size(1):
            src, dst = edge_index
            edge_msg = self.edge_proj(edge_attr)
            # Scatter add edge message to target nodes
            edge_agg = torch.zeros_like(out)
            edge_agg.index_add_(0, dst, edge_msg)
            out = out + edge_agg
        out = self.norm(out)
        return self.act(out)


class CircuitGraphSAGE(nn.Module):
    """
    Multi-layer GraphSAGE backbone with edge feature integration and residual skip connections.
    """
    def __init__(
        self,
        in_node_channels: int = 24,
        in_edge_channels: int = 12,
        hidden_channels: int = 64,
        num_layers: int = 3
    ):
        super().__init__()
        self.in_proj = nn.Sequential(
            nn.Linear(in_node_channels, hidden_channels),
            nn.LayerNorm(hidden_channels),
            nn.LeakyReLU(0.2)
        )
        self.layers = nn.ModuleList([
            EdgeConditionedSAGEConv(hidden_channels, hidden_channels, in_edge_channels)
            for _ in range(num_layers)
        ])

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor, edge_attr: torch.Tensor) -> torch.Tensor:
        h = self.in_proj(x)
        for layer in self.layers:
            h_new = layer(h, edge_index, edge_attr)
            h = h + h_new  # Residual skip connection
        return h


class CircuitGAT(nn.Module):
    """
    Multi-layer Graph Attention Network (GATv2) with native edge attribute support.
    """
    def __init__(
        self,
        in_node_channels: int = 24,
        in_edge_channels: int = 12,
        hidden_channels: int = 64,
        heads: int = 4,
        num_layers: int = 2
    ):
        super().__init__()
        self.in_proj = nn.Sequential(
            nn.Linear(in_node_channels, hidden_channels),
            nn.LayerNorm(hidden_channels),
            nn.LeakyReLU(0.2)
        )
        self.gat_layers = nn.ModuleList([
            GATv2Conv(
                hidden_channels,
                hidden_channels // heads,
                heads=heads,
                edge_dim=in_edge_channels,
                concat=True
            )
            for _ in range(num_layers)
        ])
        self.norms = nn.ModuleList([nn.LayerNorm(hidden_channels) for _ in range(num_layers)])
        self.act = nn.LeakyReLU(0.2)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor, edge_attr: torch.Tensor) -> torch.Tensor:
        h = self.in_proj(x)
        for gat, norm in zip(self.gat_layers, self.norms):
            h_new = gat(h, edge_index, edge_attr)
            h = h + self.act(norm(h_new))
        return h


class PlacementProposerHead(nn.Module):
    """
    Node-level regression head that proposes relative component positions (x, y) and rotation.
    Outputs:
      - relative coordinates (norm_x, norm_y) in [0, 1]
      - rotation index / angle
    """
    def __init__(self, hidden_channels: int = 64):
        super().__init__()
        self.mlp = nn.Sequential(
            nn.Linear(hidden_channels, hidden_channels),
            nn.LeakyReLU(0.2),
            nn.Linear(hidden_channels, 3),  # (x, y, rotation_norm)
            nn.Sigmoid()
        )

    def forward(self, node_emb: torch.Tensor) -> torch.Tensor:
        return self.mlp(node_emb)


class PlacementQualityScorerHead(nn.Module):
    """
    Graph-level regression head predicting continuous layout quality score [0, 100].
    Combines global mean and max pooling for graph-level context.
    """
    def __init__(self, hidden_channels: int = 64):
        super().__init__()
        self.mlp = nn.Sequential(
            nn.Linear(hidden_channels * 2, hidden_channels),
            nn.LeakyReLU(0.2),
            nn.Dropout(0.1),
            nn.Linear(hidden_channels, hidden_channels // 2),
            nn.LeakyReLU(0.2),
            nn.Linear(hidden_channels // 2, 1),
            nn.Sigmoid()  # Scaled to [0, 100]
        )

    def forward(self, node_emb: torch.Tensor, batch: Optional[torch.Tensor] = None) -> torch.Tensor:
        if batch is None:
            batch = torch.zeros(node_emb.size(0), dtype=torch.long, device=node_emb.device)

        mean_pool = global_mean_pool(node_emb, batch)
        max_pool = global_max_pool(node_emb, batch)
        graph_emb = torch.cat([mean_pool, max_pool], dim=-1)
        raw_score = self.mlp(graph_emb)
        return raw_score * 100.0


class GNNPlacementModel(nn.Module):
    """
    Unified GNN Placement Model combining:
      - Backbone: GraphSAGE or GAT
      - Proposal Head: Node coordinates generator
      - Scoring Head: Layout quality surrogate predictor
    """
    def __init__(
        self,
        architecture: str = "graphsage",
        base_node_channels: int = 24,
        layout_node_channels: int = 27,
        edge_channels: int = 12,
        hidden_channels: int = 64,
        num_layers: int = 3
    ):
        super().__init__()
        self.architecture = architecture.lower()
        self.hidden_channels = hidden_channels

        # Backbone for placement proposal (topology features only, dim=24)
        if self.architecture == "gat":
            self.proposer_backbone = CircuitGAT(
                in_node_channels=base_node_channels,
                in_edge_channels=edge_channels,
                hidden_channels=hidden_channels,
                num_layers=num_layers
            )
        else:
            self.proposer_backbone = CircuitGraphSAGE(
                in_node_channels=base_node_channels,
                in_edge_channels=edge_channels,
                hidden_channels=hidden_channels,
                num_layers=num_layers
            )
        self.proposer_head = PlacementProposerHead(hidden_channels)

        # Backbone for placement quality scoring (layout-aware features, dim=27)
        if self.architecture == "gat":
            self.scorer_backbone = CircuitGAT(
                in_node_channels=layout_node_channels,
                in_edge_channels=edge_channels,
                hidden_channels=hidden_channels,
                num_layers=num_layers
            )
        else:
            self.scorer_backbone = CircuitGraphSAGE(
                in_node_channels=layout_node_channels,
                in_edge_channels=edge_channels,
                hidden_channels=hidden_channels,
                num_layers=num_layers
            )
        self.scorer_head = PlacementQualityScorerHead(hidden_channels)

    def propose(self, data: Union[Data, Batch]) -> torch.Tensor:
        """
        Proposes relative coordinates [norm_x, norm_y, norm_rot] for each component node.
        Returns tensor of shape [num_nodes, 3].
        """
        # Uses first 24 features (base circuit topology, ignoring any previous layout)
        x_base = data.x[:, :24] if data.x.size(-1) > 24 else data.x
        node_emb = self.proposer_backbone(x_base, data.edge_index, data.edge_attr)
        return self.proposer_head(node_emb)

    def score(self, data: Union[Data, Batch]) -> torch.Tensor:
        """
        Predicts placement quality score [0, 100] for candidate layout.
        Returns tensor of shape [batch_size, 1].
        """
        batch = getattr(data, "batch", None)
        x = data.x
        if x.size(-1) == 24:
            # Pad with 3 default layout coordinates if pure base topology was passed
            pad = torch.full((x.size(0), 3), 0.5, dtype=x.dtype, device=x.device)
            pad[:, 2] = 0.0
            x = torch.cat([x, pad], dim=-1)
        node_emb = self.scorer_backbone(x, data.edge_index, data.edge_attr)
        return self.scorer_head(node_emb, batch=batch)

    def forward(self, data: Union[Data, Batch], mode: str = "score") -> torch.Tensor:
        if mode == "propose":
            return self.propose(data)
        return self.score(data)
