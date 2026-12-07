// Masks app identifiers in the public log as soon as they are known (expo config --json output).
import { readFileSync } from 'node:fs';
const c = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const vals = [c.name, c.slug, c.owner, c.scheme, c.ios?.bundleIdentifier, c.android?.package, c.extra?.eas?.projectId, c.ios?.appleTeamId, c.updates?.url]
  .flat().filter((v) => typeof v === 'string' && v.length >= 3);
for (const v of new Set(vals)) console.log(`::add-mask::${v}`);
console.log(`masked ${new Set(vals).size} identifiers`);
