import { build } from 'esbuild';
import { readFile, readdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

const result = await build({
  entryPoints: ['editor.mjs'],
  bundle: true,
  minify: true,
  supported: { 'template-literal': false },
  format: 'esm',
  metafile: true,
  legalComments: 'none',
  outfile: '../../ui/js/vendor/library-editor.js',
});

const packages = new Set();
for (const path of Object.keys(result.metafile.inputs)) {
  const match = path.match(/^(.*?node_modules\/(?:@[^/]+\/)?[^/]+)\//);
  if (match) packages.add(match[1]);
}
const notices = [];
for (const path of [...packages].sort()) {
  const { name, version } = JSON.parse(await readFile(join(path, 'package.json'), 'utf8'));
  const files = (await readdir(path)).filter(file => /^(?:licen[cs]e|copying)(?:\.|$)/i.test(file)).sort();
  if (!files.length) throw new Error(`Missing license for ${name}@${version}`);
  const texts = await Promise.all(files.map(file => readFile(join(path, file), 'utf8')));
  notices.push(`${name}@${version}\n\n${texts.join('\n\n').trim()}`);
}
await writeFile('../../ui/licenses/library-editor.txt', notices.join('\n\n----------------------------------------\n\n') + '\n');
