import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal localStorage + window polyfill for Node environment before importing store
const memStorage = new Map();
const mockStorage = {
  getItem: (k) => (memStorage.has(k) ? memStorage.get(k) : null),
  setItem: (k, v) => memStorage.set(k, String(v)),
  removeItem: (k) => memStorage.delete(k),
  clear: () => memStorage.clear(),
};
globalThis.localStorage = mockStorage;
globalThis.window = { localStorage: mockStorage };

const storeMod = await import('../../../.tmp-test-dist/store.js');
const useAppStore = storeMod.useAppStore ?? storeMod.default?.useAppStore;

test('store persist migration handles corrupted state safely', () => {
  const persistApi = useAppStore.persist;
  if (persistApi?.getOptions) {
    const options = persistApi.getOptions();
    assert.equal(options.version, 2);

    const migrated = options.migrate({ projects: 'invalid', activeTab: 'nope' }, 1);
    assert.ok(Array.isArray(migrated.projects));
    assert.equal(migrated.projects.length, 1);
    assert.equal(migrated.activeTab, 'spec');
    assert.equal(migrated.optimizationOptions.seed, 42);
  } else {
    assert.ok(useAppStore.getState().projects.length >= 1);
  }
});

test('optimizationOptions clamps bounds and preserves seed=0', () => {
  const store = useAppStore.getState();
  store.setOptimizationOptions({ generations: 0, popSize: 999, seed: 0 });
  const opts = useAppStore.getState().optimizationOptions;
  assert.equal(opts.generations, 1);
  assert.equal(opts.popSize, 200);
  assert.equal(opts.seed, 0);
});

test('PCB edits clear rawKicadPcb and reset routeStatus', () => {
  const store = useAppStore.getState();
  store.setRouteStatus('completed');
  store.setOptimization({
    layout: {
      width: 40,
      height: 30,
      rawKicadPcb: '(kicad_pcb)',
      components: [
        { id: 'U1', refDes: 'U1', type: 'IC', x: 10, y: 10, rotation: 0, side: 'top', footprint: 'SOT-23-6' },
      ],
    },
    paretoFront: [],
    convergence: [],
    metrics: { emiReductionPercent: 10, traceLengthReductionPercent: 5, placementTime: 1 },
  });

  const res = store.updatePcbComponent('U1', { x: 15, y: 20 });
  assert.equal(res.success, true);
  const next = useAppStore.getState();
  const active = next.projects.find((p) => p.id === next.activeProjectId);
  assert.equal(active.optimization.layout.rawKicadPcb, undefined);
  assert.equal(next.routeStatus, 'none');
});

test('hasProcessedToolCall and markToolCallProcessed are idempotent', () => {
  const store = useAppStore.getState();
  assert.equal(store.hasProcessedToolCall('call-123'), false);
  store.markToolCallProcessed('call-123');
  assert.equal(store.hasProcessedToolCall('call-123'), true);
});
