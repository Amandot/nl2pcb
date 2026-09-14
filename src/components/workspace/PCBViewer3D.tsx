'use client';

/**
 * PCBViewer3D.tsx
 * ---------------
 * Real 3D PCB board viewer using react-three-fiber + @react-three/drei.
 *
 * Props:
 *   components     – array of PCBComponent3D from the layout result
 *   boardWidthMm   – board width in mm (mapped to Three.js units 1:1)
 *   boardHeightMm  – board height in mm
 *   selectedId     – currently selected component id (from Zustand store)
 *   onSelect       – callback when a component mesh is clicked
 */

import React, { useRef, useCallback } from 'react';
import { Canvas, ThreeEvent } from '@react-three/fiber';
import { OrbitControls, Grid, Text } from '@react-three/drei';
import * as THREE from 'three';

// -----------------------------------------------------------------------
// Types (mirrored from src/lib/types.ts — no circular import)
// -----------------------------------------------------------------------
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

export interface PCBViewer3DProps {
  components: PlacedComponent[];
  boardWidthMm: number;
  boardHeightMm: number;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}

// -----------------------------------------------------------------------
// Component colour palette (by component type)
// -----------------------------------------------------------------------
const TYPE_COLORS: Record<string, string> = {
  ic:         '#3b82f6', // blue-500
  capacitor:  '#eab308', // yellow-500
  inductor:   '#f97316', // orange-500
  resistor:   '#6b7280', // gray-500
  connector:  '#14b8a6', // teal-500
  mosfet:     '#a855f7', // purple-500
  diode:      '#ec4899', // pink-500
  default:    '#94a3b8', // slate-400
};

const SELECTED_EMISSIVE = '#6366f1'; // indigo-500

function resolveColor(type: string): string {
  const t = type.toLowerCase();
  for (const key of Object.keys(TYPE_COLORS)) {
    if (t.includes(key)) return TYPE_COLORS[key];
  }
  return TYPE_COLORS.default;
}

// -----------------------------------------------------------------------
// Component height by type (visual only)
// -----------------------------------------------------------------------
function resolveHeight(type: string): number {
  const t = type.toLowerCase();
  if (t.includes('ic') || t.includes('mcu') || t.includes('mosfet')) return 1.8;
  if (t.includes('inductor')) return 2.2;
  if (t.includes('connector')) return 2.0;
  if (t.includes('capacitor')) return 1.4;
  return 0.8;
}

// -----------------------------------------------------------------------
// Single placed-component mesh
// -----------------------------------------------------------------------
interface CompMeshProps {
  comp: PlacedComponent;
  isSelected: boolean;
  boardW: number;
  boardH: number;
  onClick: (id: string) => void;
}

function ComponentMesh({ comp, isSelected, boardW, boardH, onClick }: CompMeshProps) {
  const meshRef = useRef<THREE.Mesh>(null!);

  // Centre the board at origin: shift by half dimensions
  const x = comp.x - boardW / 2;
  const y = comp.layer === 'BOTTOM' ? -0.3 : 0;  // slight lift, bottom layer sinks
  const z = -(comp.y - boardH / 2);              // Z is depth in Three.js (Y in PCB coords)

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
    <group
      position={[x, y + height / 2, z]}
      rotation={[0, (comp.rotation * Math.PI) / 180, 0]}
    >
      <mesh ref={meshRef} onClick={handleClick} castShadow receiveShadow>
        <boxGeometry args={[2.5, height, 2.5]} />
        <meshStandardMaterial
          color={baseColor}
          emissive={emissive}
          emissiveIntensity={emissiveIntensity}
          roughness={0.4}
          metalness={0.3}
        />
      </mesh>

      {/* RefDes label floating above the component */}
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
    </group>
  );
}

// -----------------------------------------------------------------------
// PCB board mesh (flat FR4-green plane)
// -----------------------------------------------------------------------
interface BoardProps {
  width: number;
  height: number;
}

function BoardMesh({ width, height }: BoardProps) {
  return (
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
  );
}

// -----------------------------------------------------------------------
// Main exported viewer component
// -----------------------------------------------------------------------
export default function PCBViewer3D({
  components,
  boardWidthMm,
  boardHeightMm,
  selectedId,
  onSelect,
}: PCBViewer3DProps) {
  return (
    <Canvas
      shadows
      camera={{
        position: [boardWidthMm * 0.6, boardHeightMm * 0.8, boardHeightMm * 0.8],
        fov: 45,
        near: 0.1,
        far: 2000,
      }}
      style={{ background: '#000000' }}
      onPointerMissed={() => onSelect(null)}
    >
      {/* Lighting */}
      <ambientLight intensity={0.5} />
      <directionalLight
        position={[boardWidthMm * 0.5, boardHeightMm, boardHeightMm * 0.5]}
        intensity={1.2}
        castShadow
        shadow-mapSize={[2048, 2048]}
      />
      <directionalLight position={[-boardWidthMm, boardHeightMm * 0.5, -boardHeightMm]} intensity={0.4} />

      {/* PCB board */}
      <BoardMesh width={boardWidthMm} height={boardHeightMm} />

      {/* Grid overlay */}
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

      {/* Placed components */}
      {components.map((comp) => (
        <ComponentMesh
          key={comp.id}
          comp={comp}
          isSelected={selectedId === comp.id}
          boardW={boardWidthMm}
          boardH={boardHeightMm}
          onClick={onSelect}
        />
      ))}

      {/* Controls */}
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
  );
}
