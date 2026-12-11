import { execFileSync } from 'node:child_process';
import { rmSync } from 'node:fs';
import path from 'node:path';

const outDir = path.resolve('.tmp-test-dist');
const tscBin = path.resolve('node_modules', '.bin', process.platform === 'win32' ? 'tsc.cmd' : 'tsc');

try {
  execFileSync(
    tscBin,
    [
      '--noEmit',
      'false',
      '--module',
      'commonjs',
      '--moduleResolution',
      'node',
      '--target',
      'es2022',
      '--esModuleInterop',
      '--skipLibCheck',
      '--outDir',
      outDir,
      'src/lib/store.ts',
    ],
    { stdio: 'inherit', shell: process.platform === 'win32' }
  );

  execFileSync(process.execPath, ['--test', 'src/lib/__tests__/store.test.mjs'], {
    stdio: 'inherit',
  });
} finally {
  rmSync(outDir, { recursive: true, force: true });
}
