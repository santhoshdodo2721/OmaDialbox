// Publish a built archive once. Authentication/network failures must stay visible.
const { spawn } = require('node:child_process');
const path = require('node:path');
function run(command, args, inherit = false) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { stdio: inherit ? 'inherit' : ['ignore', 'pipe', 'pipe'] });
    let stdout = '', stderr = '';
    if (!inherit) {
      child.stdout.on('data', data => { stdout += data; });
      child.stderr.on('data', data => { stderr += data; });
    }
    child.on('error', reject);
    child.on('close', status => resolve({ status, stdout, stderr }));
  });
}
async function main() {
const archive = path.resolve(process.argv[2] || '');
const registry = process.argv[3] || 'https://registry.npmjs.org/';
const extracted = await run('tar', ['-xOf', archive, 'package/package.json']);
if (extracted.status !== 0) throw new Error(extracted.stderr);
const manifest = JSON.parse(extracted.stdout);
const spec = `${manifest.name}@${manifest.version}`;
const flags = ['--registry', registry, '--fetch-retries=0', '--fetch-timeout=300000'];
const check = await run('npm', ['view', spec, 'version', '--json', '--prefer-online', ...flags]);
if (check.status === 0 && JSON.parse(check.stdout) === manifest.version) {
  console.log(`${spec} already exists on ${registry}; skipping publication.`);
  process.exit(0);
}
const output = `${check.stdout || ''}\n${check.stderr || ''}`;
if (!/\bE404\b/.test(output)) {
  console.error(output || check.error?.message || 'Could not check the existing package version.');
  process.exit(1);
}
const result = await run('npm', ['publish', archive, '--access=public', '--loglevel=http', ...flags], true);
process.exit(result.status ?? 1);
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
