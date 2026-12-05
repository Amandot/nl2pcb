'use client';

/**
 * PCBViewer3D.tsx
 * ---------------
 * Real 3D PCB board viewer using react-three-fiber + @react-three/drei.
 */

import React, { useRef, useCallback, Suspense, useState, useEffect } from 'react';
import { Canvas, ThreeEvent } from '@react-three/fiber';
import { OrbitControls, Grid, Text, useGLTF, Line } from '@react-three/drei';
import * as THREE from 'three';
import { BACKEND_URL } from '@/lib/api/mockClient';

export interface PlacedComponent {
  id: string;
  refDes: string;
  type: string;
  x: number;       // mm
  y: number;       // mm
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
}

const TYPE_COLORS: Record<string, string> = {
  ic:         '#3b82f6',
  capacitor:  '#eab308',
  inductor:   '#f97316',
  resistor:   '#6b7280',
  connector:  '#14b8a6',
  mosfet:     '#a855f7',
  diode:      '#ec4899',
  default:    '#94a3b8',
};

const SELECTED_EMISSIVE = '#6366f1';

function resolveColor(type: string): string {
  const t = type.toLowerCase();
  for (const key of Object.keys(TYPE_COLORS)) {
    if (t.includes(key)) return TYPE_COLORS[key];
  }
  return TYPE_COLORS.default;
}

function resolveHeight(type: string): number {
  const t = type.toLowerCase();
  if (t.includes('ic') || t.includes('mcu') || t.includes('mosfet')) return 1.8;
  if (t.includes('inductor')) return 2.2;
  if (t.includes('connector')) return 2.0;
  if (t.includes('capacitor')) return 1.4;
  return 0.8;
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
  const meshRef = useRef<THREE.Mesh>(null!);
  const x = comp.x - boardW / 2;
  const y = comp.layer === 'BOTTOM' ? -0.3 : 0;
  const z = -(comp.y - boardH / 2);

  const height = resolveHeight(comp.type);
  const baseColor = resolveColor(comp.type);
  const emissive = isSelected ? SELECTED_EMISSIVE : '#000000';
  const emissiveIntensity = isSelected ? 0.6 : 0;

  const handleClick = useCallback(
    (e: ThreeEvent<MouseEvent>) => {
      e.stopPropagation();
      onClick(comp.id);
    },
    [comp.id, onClick]
  );

  return (
    <group position={[x, y + height / 2, z]}>
      <mesh
        ref={meshRef}
        onClick={handleClick}
        castShadow
        receiveShadow
        rotation={[0, (comp.rotation * Math.PI) / 180, 0]}
      >
        <boxGeometry args={[2.5, height, 2.5]} />
        <meshStandardMaterial
          color={baseColor}
          emissive={emissive}
          emissiveIntensity={emissiveIntensity}
          roughness={0.4}
          metalness={0.3}
        />
      </mesh>
      {showSilkscreen && (
        <Text
          position={[0, height / 2 + 0.6, 0]}
          fontSize={1.0}
          color={isSelected ? '#a5b4fc' : '#e2e8f0'}
          anchorX="center"
          anchorY="middle"
          rotation={[-Math.PI / 4, 0, 0]}
        >
          {comp.refDes}
        </Text>
      )}
    </group>
  );
}

function CopperTraces({ components, ratsnest, boardW, boardH }: { components: PlacedComponent[]; ratsnest: RatsnestConnection[]; boardW: number; boardH: number }) {
  // Draw Manhattan-routed F.Cu copper traces from ratsnest or adjacent component pairs
  const segments: Array<{ pts: [number, number, number][]; color: string }> = [];

  if (ratsnest.length > 0) {
    for (const conn of ratsnest) {
      const x1 = conn.fromPadXY[0] - boardW / 2;
      const z1 = -(conn.fromPadXY[1] - boardH / 2);
      const x2 = conn.toPadXY[0] - boardW / 2;
      const z2 = -(conn.toPadXY[1] - boardH / 2);
      const midX = (x1 + x2) / 2;
      segments.push({
        pts: [[x1, 0, z1], [midX, 0, z1], [midX, 0, z2], [x2, 0, z2]],
        color: conn.netName.toLowerCase().includes('gnd') ? '#38bdf8' : '#d97706',
      });
    }
  } else if (components.length > 1) {
    for (let i = 0; i < components.length - 1; i++) {
      const a = components[i];
      const b = components[i + 1];
      const x1 = a.x - boardW / 2;
      const z1 = -(a.y - boardH / 2);
      const x2 = b.x - boardW / 2;
      const z2 = -(b.y - boardH / 2);
      segments.push({
        pts: [[x1, 0, z1], [x2, 0, z1], [x2, 0, z2]],
        color: '#d97706',
      });
    }
  }

  return (
    <group position={[0, 0.08, 0]}>
      {segments.map((seg, idx) => (
        <Line key={idx} points={seg.pts} color={seg.color} lineWidth={2.2} />
      ))}
    </group>
  );
}

function EmiNearFieldOverlay({ components, boardW, boardH }: { components: PlacedComponent[]; boardW: number; boardH: number }) {
  const hotspots = components.filter((c) => {
    const t = c.type.toLowerCase();
    return t.includes('ic') || t.includes('inductor') || t.includes('mosfet') || t.includes('mcu');
  });
  const targets = hotspots.length > 0 ? hotspots : components.slice(0, 2);

  return (
    <group position={[0, 0.12, 0]}>
      {targets.map((c) => {
        const x = c.x - boardW / 2;
        const z = -(c.y - boardH / 2);
        return (
          <group key={c.id} position={[x, 0, z]} rotation={[-Math.PI / 2, 0, 0]}>
            <mesh>
              <ringGeometry args={[0.1, 4.5, 32]} />
              <meshBasicMaterial color="#ef4444" transparent opacity={0.28} />
            </mesh>
            <mesh>
              <ringGeometry args={[4.5, 8.0, 32]} />
              <meshBasicMaterial color="#f59e0b" transparent opacity={0.14} />
            </mesh>
          </group>
        );
      })}
    </group>
  );
}

function BoardMesh({ width, height, showSilkscreen }: { width: number; height: number; showSilkscreen: boolean }) {
  return (
    <group>
      <mesh position={[0, -0.2, 0]} receiveShadow>
        <boxGeometry args={[width, 0.4, height]} />
        <meshStandardMaterial
          color="#0f2910"
          roughness={0.85}
          metalness={0.05}
          emissive="#051005"
          emissiveIntensity={0.2}
        />
      </mesh>
      {showSilkscreen && (
        <Text
          position={[0, 0.05, height / 2 - 2.2]}
          fontSize={1.3}
          color="#d4d4d8"
          anchorX="center"
          anchorY="middle"
          rotation={[-Math.PI / 2, 0, 0]}
        >
          NL2PCB SYNTHESIZED • CISPR-32
        </Text>
      )}
    </group>
  );
}

function GLBModel({ url, boardW, boardH }: { url: string; boardW: number; boardH: number }) {
  const { scene } = useGLTF(url);
  // Center the GLB board at origin.
  // KiCad typically exports with top-left origin or arbitrary origin. 
  // We offset it by -boardW/2, -boardH/2. KiCad Z is up in GLB, but might need rotation.
  // We'll apply standard centering if needed, but often KiCad GLB has center at (W/2, -H/2).
  // Let's just render the scene.
  return <primitive object={scene} position={[-boardW / 2, 0, boardH / 2]} rotation={[-Math.PI/2, 0, 0]} />;
}

function RatsnestLines({ ratsnest, boardW, boardH }: { ratsnest: RatsnestConnection[], boardW: number, boardH: number }) {
  return (
    <group position={[0, 0.5, 0]}>
      {ratsnest.map((conn, idx) => {
        const x1 = conn.fromPadXY[0] - boardW / 2;
        const z1 = -(conn.fromPadXY[1] - boardH / 2);
        const x2 = conn.toPadXY[0] - boardW / 2;
        const z2 = -(conn.toPadXY[1] - boardH / 2);
        
        let color = "#ffffff";
        if (conn.netName.toLowerCase().includes("v")) color = "#ef4444";
        if (conn.netName.toLowerCase().includes("gnd")) color = "#3b82f6";
        
        return (
          <Line
            key={idx}
            points={[[x1, 0, z1], [x2, 0, z2]]}
            color={color}
            lineWidth={1}
            dashed={false}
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
}: PCBViewer3DProps) {
  const glbUrl = `${BACKEND_URL}/api/projects/${projectId}/board.glb`;
  const [useGlb, setUseGlb] = useState(false);

  useEffect(() => {
    // Check if GLB is available
    fetch(glbUrl)
      .then(res => {
        if (res.ok) setUseGlb(true);
        else setUseGlb(false);
      })
      .catch(() => setUseGlb(false));
  }, [glbUrl]);

  const cameraPos: [number, number, number] =
    viewMode === '2d'
      ? [0, Math.max(boardWidthMm, boardHeightMm) * 1.15, 0.01]
      : [boardWidthMm * 0.6, boardHeightMm * 0.8, boardHeightMm * 0.8];

  return (
    <div className="relative w-full h-full">
      {ratsnest.length > 0 && !useGlb && showRatsnest && (
        <div className="absolute top-2 left-2 z-10 px-2 py-1 bg-black/60 rounded text-[10px] text-zinc-300 font-mono border border-zinc-800">
          Ratsnest ({ratsnest.length} nets)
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
        <ambientLight intensity={0.5} />
        <directionalLight
          position={[boardWidthMm * 0.5, boardHeightMm, boardHeightMm * 0.5]}
          intensity={1.2}
          castShadow
          shadow-mapSize={[2048, 2048]}
        />
        <directionalLight position={[-boardWidthMm, boardHeightMm * 0.5, -boardHeightMm]} intensity={0.4} />

        <Grid
          args={[boardWidthMm * 2, boardHeightMm * 2]}
          cellSize={5}
          cellThickness={0.3}
          cellColor="#1a4a1a"
          sectionSize={25}
          sectionThickness={0.6}
          sectionColor="#2a6a2a"
          fadeDistance={boardWidthMm * 4}
          fadeStrength={1}
          position={[0, -0.01, 0]}
        />

        <Suspense fallback={null}>
          {useGlb ? (
            <GLBModel url={glbUrl} boardW={boardWidthMm} boardH={boardHeightMm} />
          ) : (
            <>
              <BoardMesh width={boardWidthMm} height={boardHeightMm} showSilkscreen={showSilkscreen} />
              {showTraces && (
                <CopperTraces components={components} ratsnest={ratsnest} boardW={boardWidthMm} boardH={boardHeightMm} />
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
          )}
        </Suspense>

        <OrbitControls
          makeDefault
          enablePan
          enableZoom
          enableRotate
          minDistance={5}
          maxDistance={boardWidthMm * 5}
          target={[0, 0, 0]}
        />
      </Canvas>
    </div>
  );
}
