import { fileURLToPath } from 'node:url';
import { mergeConfig, type UserConfig } from 'vite';
import workspace from './vite.config';

/** The admin app is a separate build with its own address. The workspace build never contains it. */
export default (environment: { mode: string; command: 'build' | 'serve' }) => mergeConfig(
  (workspace as (value: typeof environment) => UserConfig)(environment), {
    root: fileURLToPath(new URL('./admin', import.meta.url)),
    build: { outDir: '../dist-admin', emptyOutDir: true },
    server: { port: 5174, fs: { allow: ['..'] } },
  });
