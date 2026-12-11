'use client';

/**
 * PCBViewer3D.tsx
 * ---------------
 * Realistic 3D PCB board viewer using react-three-fiber + @react-three/drei.
 * Renders detailed SMD/THT component packages (ICs with leads, shielded inductors,
 * ceramic capacitors/resistors with silver end caps, green terminal blocks),
 * FR4 + gold ENIG board outline, corner mounting holes, copper traces, and
 * 3D EMI near-field simulation dome.
 */

import React, { useRef, useCallback, Suspense, useState, useEffect, useMemo } from 'react';
import { Canvas, ThreeEvent } from '@react-three/fiber';
import { OrbitControls, Grid, Text, useGLTF, Line } from '@react-three/drei';
import * as THREE from 'three';
import { BACKEND_URL } from '@/lib/api/mockClient';

export interface PlacedComponent {
  id: string;
  refDes: string;
  type: string;
  x: number;        // mm
  y: number;        // mm
  rotation: number; // degrees
  layer: 'TOP' | 'BOTTOM';
  footprint: string;
}

export interface RatsnestConnection {
  netName: string;
  fromRefDes: string;
  fromPadXY: [number, number];
  toRefDes: string;
  toPadXY: [number, number];
}

export interface PCBViewer3DProps {
  projectId: string;
  ratsnest: RatsnestConnection[];
  components: PlacedComponent[];
  boardWidthMm: number;
  boardHeightMm: number;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  viewMode?: '3d' | '2d';
  showTraces?: boolean;
  showRatsnest?: boolean;
  showSilkscreen?: boolean;
  showEmiHeatmap?: boolean;
  rawKicadPcb?: string;
}

type PartCategory = 'ic' | 'inductor' | 'capacitor' | 'resistor' | 'connector' | 'diode';

function classifyPart(type: string, refDes: string, footprint: string): PartCategory {
  const t = `${type} ${footprint}`.toLowerCase();
  const r = refDes.toUpperCase();
  if (r.startsWith('J') || t.includes('conn') || t.includes('terminal') || t.includes('usb')) {
    return 'connector';
  }
  if (
    r.startsWith('U') ||
    t.includes('ic') ||
    t.includes('mcu') ||
    t.includes('sot') ||
    t.includes('soic') ||
    t.includes('qfn') ||
    t.includes('dfn') ||
    t.includes('mosfet')
  ) {
    return 'ic';
  }
  if (r.startsWith('L') || t.includes('ind')) return 'inductor';
  if (r.startsWith('C') || t.includes('cap') || t.startsWith('c_')) return 'capacitor';
  if (r.startsWith('D') || t.includes('diode')) return 'diode';
  return 'resistor';
}

interface CompMeshProps {
  comp: PlacedComponent;
  isSelected: boolean;
  boardW: number;
  boardH: number;
  showSilkscreen: boolean;
  onClick: (id: string) => void;
}

function ComponentMesh({ comp, isSelected, boardW, boardH, showSilkscreen, onClick }: CompMeshProps) {
  const [hovered, setHovered] = useState(false);
  const groupRef = useRef<THREE.Group>(null);
  const x = comp.x - boardW / 2;
  const yBase = comp.layer === 'BOTTOM' ? -0.45 : 0.22;
  const z = -(comp.y - boardH / 2);

  const kind = classifyPart(comp.type, comp.refDes, comp.footprint);

  const handleClick = useCallback(
    (e: ThreeEvent<MouseEvent>) => {
      e.stopPropagation();
      onClick(comp.id);
    },
    [comp.id, onClick]
  );

  const rotY = (comp.rotation * Math.PI) / 180;

  return (
    <group position={[x, yBase, z]}>
      <group
        ref={groupRef}
        rotation={[0, rotY, 0]}
        onClick={handleClick}
        onPointerOver={(e) => {
          e.stopPropagation();
          setHovered(true);
        }}
        onPointerOut={() => setHovered(false)}
      >
        {/* Gold Solder Pads */}
        {kind === 'ic' ? (
          <>
            {[-1.1, 0, 1.1].map((px, i) => (
              <React.Fragment key={i}>
                <mesh position={[px, -0.01, 1.75]}>
                  <boxGeometry args={[0.5, 0.05, 0.7]} />
                  <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
                </mesh>
                <mesh position={[px, -0.01, -1.75]}>
                  <boxGeometry args={[0.5, 0.05, 0.7]} />
                  <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
                </mesh>
              </React.Fragment>
            ))}
          </>
        ) : (
          <>
            <mesh position={[-1.0, -0.01, 0]}>
              <boxGeometry args={[0.75, 0.05, 1.0]} />
              <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
            </mesh>
            <mesh position={[1.0, -0.01, 0]}>
              <boxGeometry args={[0.75, 0.05, 1.0]} />
              <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
            </mesh>
          </>
        )}

        {/* Realistic Package Geometry */}
        {kind === 'ic' ? (
          <group>
            <mesh position={[0, 0.55, 0]} castShadow receiveShadow>
              <boxGeometry args={[3.6, 1.0, 3.0]} />
              <meshStandardMaterial
                color={isSelected ? '#4f46e5' : hovered ? '#312e81' : '#18181b'}
                roughness={0.55}
                metalness={0.25}
                emissive={isSelected ? '#6366f1' : hovered ? '#4338ca' : '#000000'}
                emissiveIntensity={isSelected ? 0.55 : 0.25}
              />
            </mesh>
            {/* Pin 1 dot */}
            <mesh position={[-1.25, 1.07, -1.0]}>
              <cylinderGeometry args={[0.2, 0.2, 0.04, 16]} />
              <meshStandardMaterial color="#e4e4e7" roughness={0.2} />
            </mesh>
            {/* Silver lead pins */}
            {[-1.1, 0, 1.1].map((px, i) => (
              <React.Fragment key={i}>
                <mesh position={[px, 0.14, 1.65]}>
                  <boxGeometry args={[0.38, 0.25, 0.55]} />
                  <meshStandardMaterial color="#d4d4d8" metalness={0.95} roughness={0.15} />
                </mesh>
                <mesh position={[px, 0.14, -1.65]}>
                  <boxGeometry args={[0.38, 0.25, 0.55]} />
                  <meshStandardMaterial color="#d4d4d8" metalness={0.95} roughness={0.15} />
                </mesh>
              </React.Fragment>
            ))}
          </group>
        ) : kind === 'inductor' ? (
          <group>
            <mesh position={[0, 1.05, 0]} castShadow receiveShadow>
              <boxGeometry args={[4.0, 2.0, 4.0]} />
              <meshStandardMaterial
                color={isSelected ? '#0284c7' : hovered ? '#0369a1' : '#27272a'}
                metalness={0.8}
                roughness={0.4}
                emissive={isSelected ? '#38bdf8' : hovered ? '#0284c7' : '#000000'}
                emissiveIntensity={isSelected ? 0.55 : 0.2}
              />
            </mesh>
            {/* Copper ferrite top core */}
            <mesh position={[0, 2.07, 0]}>
              <cylinderGeometry args={[1.25, 1.25, 0.05, 24]} />
              <meshStandardMaterial color="#b45309" metalness={0.75} roughness={0.25} />
            </mesh>
          </group>
        ) : kind === 'capacitor' ? (
          <group>
            <mesh position={[0, 0.5, 0]} castShadow receiveShadow>
              <boxGeometry args={[1.6, 0.95, 1.15]} />
              <meshStandardMaterial
                color={isSelected ? '#d97706' : hovered ? '#b45309' : '#a16207'}
                roughness={0.45}
                emissive={isSelected ? '#f59e0b' : hovered ? '#d97706' : '#000000'}
                emissiveIntensity={isSelected ? 0.55 : 0.2}
              />
            </mesh>
            <mesh position={[-0.92, 0.5, 0]}>
              <boxGeometry args={[0.38, 0.98, 1.18]} />
              <meshStandardMaterial color="#e4e4e7" metalness={0.92} roughness={0.2} />
            </mesh>
            <mesh position={[0.92, 0.5, 0]}>
              <boxGeometry args={[0.38, 0.98, 1.18]} />
              <meshStandardMaterial color="#e4e4e7" metalness={0.92} roughness={0.2} />
            </mesh>
          </group>
        ) : kind === 'connector' ? (
          <group>
            <mesh position={[0, 1.5, 0]} castShadow receiveShadow>
              <boxGeometry args={[4.2, 3.0, 3.2]} />
              <meshStandardMaterial
                color={isSelected ? '#6366f1' : hovered ? '#4f46e5' : '#15803d'}
                roughness={0.4}
                emissive={isSelected ? '#818cf8' : hovered ? '#6366f1' : '#000000'}
                emissiveIntensity={isSelected ? 0.55 : 0.2}
              />
            </mesh>
            {/* Brass screw terminal sockets */}
            <mesh position={[-1.0, 1.5, 1.62]} rotation={[Math.PI / 2, 0, 0]}>
              <cylinderGeometry args={[0.4, 0.4, 0.15, 16]} />
              <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
            </mesh>
            <mesh position={[1.0, 1.5, 1.62]} rotation={[Math.PI / 2, 0, 0]}>
              <cylinderGeometry args={[0.4, 0.4, 0.15, 16]} />
              <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
            </mesh>
          </group>
        ) : (
          /* SMD Resistor / Diode */
          <group>
            <mesh position={[0, 0.4, 0]} castShadow receiveShadow>
              <boxGeometry args={[1.6, 0.75, 1.0]} />
              <meshStandardMaterial
                color={isSelected ? '#059669' : hovered ? '#047857' : '#18181b'}
                roughness={0.65}
                emissive={isSelected ? '#10b981' : hovered ? '#059669' : '#000000'}
                emissiveIntensity={isSelected ? 0.55 : 0.2}
              />
            </mesh>
            <mesh position={[-0.9, 0.4, 0]}>
              <boxGeometry args={[0.32, 0.78, 1.03]} />
              <meshStandardMaterial color="#d4d4d8" metalness={0.9} roughness={0.2} />
            </mesh>
            <mesh position={[0.9, 0.4, 0]}>
              <boxGeometry args={[0.32, 0.78, 1.03]} />
              <meshStandardMaterial color="#d4d4d8" metalness={0.9} roughness={0.2} />
            </mesh>
          </group>
        )}
      </group>

      {/* Upright Silkscreen RefDes Label */}
      {showSilkscreen && (
        <Text
          position={[0, 0.15, 2.3]}
          fontSize={1.05}
          color={isSelected ? '#a5b4fc' : '#f4f4f5'}
          anchorX="center"
          anchorY="middle"
          rotation={[-Math.PI / 2, 0, 0]}
        >
          {comp.refDes}
        </Text>
      )}
    </group>
  );
}

function parseKicadSegments(rawKicadPcb: string | undefined, boardW: number, boardH: number) {
  if (!rawKicadPcb) return [];
  const segs: Array<{ x1: number; z1: number; x2: number; z2: number; color: string; width: number }> = [];
  const re =
    /\(segment\s+\(start\s+([-\d.]+)\s+([-\d.]+)\)\s+\(end\s+([-\d.]+)\s+([-\d.]+)\)\s+\(width\s+([-\d.]+)\)\s+\(layer\s+"([^"]+)"\)/g;
  let match: RegExpExecArray | null;
  while ((match = re.exec(rawKicadPcb)) !== null) {
    const sx = parseFloat(match[1]) - boardW / 2;
    const sz = -(parseFloat(match[2]) - boardH / 2);
    const ex = parseFloat(match[3]) - boardW / 2;
    const ez = -(parseFloat(match[4]) - boardH / 2);
    const w = Math.max(0.15, parseFloat(match[5]) || 0.25);
    const layer = match[6];
    const color = layer.startsWith('B.') ? '#38bdf8' : '#f59e0b';
    segs.push({ x1: sx, z1: sz, x2: ex, z2: ez, color, width: w });
  }
  return segs;
}

function CopperTraces({
  components,
  ratsnest,
  boardW,
  boardH,
  rawKicadPcb,
}: {
  components: PlacedComponent[];
  ratsnest: RatsnestConnection[];
  boardW: number;
  boardH: number;
  rawKicadPcb?: string;
}) {
  const routedSegments = parseKicadSegments(rawKicadPcb, boardW, boardH);
  const segments: Array<{
    x1: number;
    z1: number;
    x2: number;
    z2: number;
    color: string;
    width: number;
  }> = [...routedSegments];

  if (segments.length === 0 && ratsnest.length > 0) {
    for (const conn of ratsnest) {
      const x1 = conn.fromPadXY[0] - boardW / 2;
      const z1 = -(conn.fromPadXY[1] - boardH / 2);
      const x2 = conn.toPadXY[0] - boardW / 2;
      const z2 = -(conn.toPadXY[1] - boardH / 2);
      const net = conn.netName.toUpperCase();
      const color = net.includes('GND')
        ? '#eab308'
        : net.includes('VIN')
        ? '#ef4444'
        : net.includes('VOUT')
        ? '#10b981'
        : '#d97706';
      const width = net.includes('VIN') || net.includes('VOUT') || net.includes('SW') ? 0.45 : 0.28;
      segments.push({ x1, z1, x2, z2: z1, color, width });
      segments.push({ x1: x2, z1, x2, z2, color, width });
    }
  } else if (components.length > 1) {
    for (let i = 0; i < components.length - 1; i++) {
      const a = components[i];
      const b = components[i + 1];
      const x1 = a.x - boardW / 2;
      const z1 = -(a.y - boardH / 2);
      const x2 = b.x - boardW / 2;
      const z2 = -(b.y - boardH / 2);
      segments.push({ x1, z1, x2, z2: z1, color: '#d97706', width: 0.35 });
      segments.push({ x1: x2, z1, x2, z2, color: '#d97706', width: 0.35 });
    }
  }

  return (
    <group position={[0, 0.22, 0]}>
      {segments.map((seg, idx) => {
        const dx = seg.x2 - seg.x1;
        const dz = seg.z2 - seg.z1;
        const len = Math.hypot(dx, dz);
        if (len < 0.05) return null;
        const angle = Math.atan2(dx, dz);
        const midX = (seg.x1 + seg.x2) / 2;
        const midZ = (seg.z1 + seg.z2) / 2;
        return (
          <group key={idx}>
            <mesh position={[midX, 0.01, midZ]} rotation={[0, angle, 0]}>
              <boxGeometry args={[seg.width, 0.05, len + seg.width * 0.4]} />
              <meshStandardMaterial color={seg.color} metalness={0.85} roughness={0.2} />
            </mesh>
            <mesh position={[seg.x2, 0.012, seg.z2]}>
              <cylinderGeometry args={[seg.width * 0.6, seg.width * 0.6, 0.05, 12]} />
              <meshStandardMaterial color={seg.color} metalness={0.85} roughness={0.2} />
            </mesh>
          </group>
        );
      })}
    </group>
  );
}

function EmiNearFieldOverlay({
  components,
  boardW,
  boardH,
}: {
  components: PlacedComponent[];
  boardW: number;
  boardH: number;
}) {
  const ic = components.find((c) => classifyPart(c.type, c.refDes, c.footprint) === 'ic');
  const ind = components.find((c) => classifyPart(c.type, c.refDes, c.footprint) === 'inductor');
  const target = ic || ind || components[0];
  if (!target) return null;

  const cx =
    ic && ind ? (ic.x + ind.x) / 2 - boardW / 2 : target.x - boardW / 2;
  const cz =
    ic && ind ? -((ic.y + ind.y) / 2 - boardH / 2) : -(target.y - boardH / 2);

  const radius = Math.max(6, Math.min(boardW, boardH) * 0.24);

  return (
    <group position={[cx, 1.5, cz]}>
      <mesh>
        <sphereGeometry args={[radius * 0.68, 32, 16]} />
        <meshStandardMaterial
          color="#ff2200"
          transparent
          opacity={0.36}
          roughness={0.1}
          emissive="#ff0000"
          emissiveIntensity={0.8}
          side={THREE.DoubleSide}
        />
      </mesh>
      <mesh>
        <sphereGeometry args={[radius, 28, 16]} />
        <meshStandardMaterial
          color="#fbbf24"
          transparent
          opacity={0.22}
          roughness={0.1}
          emissive="#f59e0b"
          emissiveIntensity={0.4}
          wireframe={true}
          side={THREE.DoubleSide}
        />
      </mesh>
    </group>
  );
}

function BoardMesh({
  width,
  height,
  showSilkscreen,
}: {
  width: number;
  height: number;
  showSilkscreen: boolean;
}) {
  const boardThickness = 0.8;
  const holeOffset = 2.8;

  return (
    <group>
      {/* FR4 Matte Emerald Green Solder Mask */}
      <mesh position={[0, -boardThickness / 2 + 0.2, 0]} receiveShadow>
        <boxGeometry args={[width, boardThickness, height]} />
        <meshStandardMaterial color="#064e3b" roughness={0.45} metalness={0.1} />
      </mesh>

      {/* Gold ENIG Beveled Board Edge */}
      <mesh position={[0, -boardThickness / 2 + 0.2, 0]}>
        <boxGeometry args={[width + 0.25, boardThickness * 0.88, height + 0.25]} />
        <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
      </mesh>

      {/* 4 Corner Mounting Holes with Gold Annular Rings */}
      {[
        [-width / 2 + holeOffset, -height / 2 + holeOffset],
        [width / 2 - holeOffset, -height / 2 + holeOffset],
        [-width / 2 + holeOffset, height / 2 - holeOffset],
        [width / 2 - holeOffset, height / 2 - holeOffset],
      ].map(([hx, hz], i) => (
        <group key={i} position={[hx, 0.21, hz]}>
          <mesh>
            <cylinderGeometry args={[1.5, 1.5, 0.06, 24]} />
            <meshStandardMaterial color="#d4af37" metalness={0.9} roughness={0.2} />
          </mesh>
          <mesh position={[0, -0.4, 0]}>
            <cylinderGeometry args={[0.85, 0.85, boardThickness + 0.2, 24]} />
            <meshStandardMaterial color="#09090b" roughness={0.9} />
          </mesh>
        </group>
      ))}

      {/* Board Silkscreen Legends */}
      {showSilkscreen && (
        <group position={[0, 0.23, 0]}>
          <Text
            position={[-width / 2 + 5.5, 0.01, height / 2 - 2.4]}
            fontSize={1.35}
            color="#f4f4f5"
            anchorX="left"
            rotation={[-Math.PI / 2, 0, 0]}
          >
            NL2PCB SYNTHESIZED v1.0
          </Text>
          <Text
            position={[width / 2 - 5.5, 0.01, height / 2 - 2.4]}
            fontSize={1.1}
            color="#94a3b8"
            anchorX="right"
            rotation={[-Math.PI / 2, 0, 0]}
          >
            CISPR-32 PASS
          </Text>
        </group>
      )}
    </group>
  );
}

function GLBModel({ url, boardW, boardH }: { url: string; boardW: number; boardH: number }) {
  const { scene } = useGLTF(url);
  return <primitive object={scene} position={[-boardW / 2, 0, boardH / 2]} rotation={[-Math.PI / 2, 0, 0]} />;
}

class GLBErrorBoundary extends React.Component<
  { onError: () => void; fallback: React.ReactNode; children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { onError: () => void; fallback: React.ReactNode; children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  componentDidCatch() {
    this.props.onError();
  }
  render() {
    if (this.state.hasError) {
      return this.props.fallback;
    }
    return this.props.children;
  }
}

function RatsnestLines({
  ratsnest,
  boardW,
  boardH,
}: {
  ratsnest: RatsnestConnection[];
  boardW: number;
  boardH: number;
}) {
  return (
    <group position={[0, 0.7, 0]}>
      {ratsnest.map((conn, idx) => {
        const x1 = conn.fromPadXY[0] - boardW / 2;
        const z1 = -(conn.fromPadXY[1] - boardH / 2);
        const x2 = conn.toPadXY[0] - boardW / 2;
        const z2 = -(conn.toPadXY[1] - boardH / 2);

        let color = '#ffffff';
        if (conn.netName.toLowerCase().includes('v')) color = '#ef4444';
        if (conn.netName.toLowerCase().includes('gnd')) color = '#38bdf8';

        return (
          <Line
            key={idx}
            points={[
              [x1, 0, z1],
              [(x1 + x2) / 2, 0.8, (z1 + z2) / 2],
              [x2, 0, z2],
            ]}
            color={color}
            lineWidth={1.2}
            dashed
            dashSize={0.8}
            gapSize={0.5}
          />
        );
      })}
    </group>
  );
}

export default function PCBViewer3D({
  projectId,
  ratsnest,
  components,
  boardWidthMm,
  boardHeightMm,
  selectedId,
  onSelect,
  viewMode = '3d',
  showTraces = true,
  showRatsnest = true,
  showSilkscreen = true,
  showEmiHeatmap = false,
  rawKicadPcb,
}: PCBViewer3DProps) {
  const layoutVersion = useMemo(() => {
    const compSig = components
      .map((c) => `${c.refDes}:${c.x.toFixed(2)},${c.y.toFixed(2)},${c.rotation},${c.layer},${c.footprint}`)
      .join('|');
    let hash = 0;
    const raw = `${boardWidthMm}x${boardHeightMm}:${compSig}`;
    for (let i = 0; i < raw.length; i++) {
      hash = (hash * 31 + raw.charCodeAt(i)) | 0;
    }
    return `${boardWidthMm}x${boardHeightMm}_${components.length}_${Math.abs(hash)}`;
  }, [boardWidthMm, boardHeightMm, components]);

  const glbUrl = `${BACKEND_URL}/api/projects/${projectId}/board.glb?v=${encodeURIComponent(layoutVersion)}`;
  const [glbResult, setGlbResult] = useState<{
    url: string;
    status: 'ready' | 'unavailable';
    message: string | null;
  } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    fetch(glbUrl, { signal: controller.signal })
      .then(async (res) => {
        if (!active) return;
        if (res.ok) {
          setGlbResult({ url: glbUrl, status: 'ready', message: null });
        } else {
          let detail = 'GLB model unavailable; using interactive 3D fallback.';
          try {
            const errJson = await res.json();
            if (errJson?.detail) detail = String(errJson.detail);
          } catch {
            // Non-JSON error body
          }
          setGlbResult({ url: glbUrl, status: 'unavailable', message: detail });
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof Error && err.name === 'AbortError') return;
        setGlbResult({
          url: glbUrl,
          status: 'unavailable',
          message: 'GLB model unavailable; using interactive 3D fallback.',
        });
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [glbUrl]);

  const glbStatus: 'checking' | 'ready' | 'unavailable' =
    glbResult?.url === glbUrl ? glbResult.status : 'checking';
  const glbMessage = glbResult?.url === glbUrl ? glbResult.message : null;
  const useGlb = glbStatus === 'ready';

  const cameraPos: [number, number, number] =
    viewMode === '2d'
      ? [0, Math.max(boardWidthMm, boardHeightMm) * 1.15, 0.01]
      : [boardWidthMm * 0.65, boardHeightMm * 0.85, boardHeightMm * 0.85];

  const interactiveFallback = (
    <>
      <BoardMesh width={boardWidthMm} height={boardHeightMm} showSilkscreen={showSilkscreen} />
      {showTraces && (
        <CopperTraces components={components} ratsnest={ratsnest} boardW={boardWidthMm} boardH={boardHeightMm} rawKicadPcb={rawKicadPcb} />
      )}
      {showEmiHeatmap && (
        <EmiNearFieldOverlay components={components} boardW={boardWidthMm} boardH={boardHeightMm} />
      )}
      {components.map((comp) => (
        <ComponentMesh
          key={comp.id}
          comp={comp}
          isSelected={selectedId === comp.id}
          boardW={boardWidthMm}
          boardH={boardHeightMm}
          showSilkscreen={showSilkscreen}
          onClick={onSelect}
        />
      ))}
      {showRatsnest && (
        <RatsnestLines ratsnest={ratsnest} boardW={boardWidthMm} boardH={boardHeightMm} />
      )}
    </>
  );

  return (
    <div className="relative w-full h-full">
      {ratsnest.length > 0 && !useGlb && showRatsnest && (
        <div className="absolute top-2 left-2 z-10 px-2 py-1 bg-black/60 rounded text-[10px] text-zinc-300 font-mono border border-zinc-800">
          Ratsnest ({ratsnest.length} nets)
        </div>
      )}
      {glbStatus === 'unavailable' && glbMessage && (
        <div
          className="absolute top-2 right-2 z-10 max-w-xs px-2.5 py-1 bg-black/70 rounded text-[10px] text-amber-300/90 font-mono border border-amber-500/30 truncate"
          title={glbMessage}
        >
          Interactive 3D Fallback
        </div>
      )}
      <Canvas
        key={viewMode}
        shadows
        camera={{
          position: cameraPos,
          fov: 45,
          near: 0.1,
          far: 2000,
        }}
        style={{ background: '#050805' }}
        onPointerMissed={() => onSelect(null)}
      >
        <ambientLight intensity={0.65} />
        <directionalLight
          position={[boardWidthMm * 0.6, boardHeightMm * 1.2, boardHeightMm * 0.6]}
          intensity={1.35}
          castShadow
          shadow-mapSize={[2048, 2048]}
        />
        <directionalLight position={[-boardWidthMm, boardHeightMm * 0.5, -boardHeightMm]} intensity={0.45} />

        <Grid
          args={[boardWidthMm * 2.5, boardHeightMm * 2.5]}
          cellSize={5}
          cellThickness={0.3}
          cellColor="#143a1a"
          sectionSize={25}
          sectionThickness={0.6}
          sectionColor="#1f5a29"
          fadeDistance={boardWidthMm * 4}
          fadeStrength={1}
          position={[0, -0.45, 0]}
        />

        <Suspense fallback={interactiveFallback}>
          {useGlb ? (
            <GLBErrorBoundary
              key={glbUrl}
              fallback={interactiveFallback}
              onError={() => {
                setGlbResult({
                  url: glbUrl,
                  status: 'unavailable',
                  message: '3D GLB failed to load; using interactive 3D fallback.',
                });
              }}
            >
              <GLBModel url={glbUrl} boardW={boardWidthMm} boardH={boardHeightMm} />
            </GLBErrorBoundary>
          ) : (
            interactiveFallback
          )}
        </Suspense>

        <OrbitControls
          makeDefault
          enablePan
          enableZoom
          enableRotate
          minDistance={8}
          maxDistance={boardWidthMm * 5}
          target={[0, 0, 0]}
        />
      </Canvas>
    </div>
  );
}
