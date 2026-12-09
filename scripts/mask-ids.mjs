// Masks app identifiers in the public log as soon as they are known (expo config --json output).
import { readFileSync } from 'node:fs';
const c = JSON.parse(readFileSync(process.argv[2], 'utf8'));
// eas.json (next to the config) carries the App Store app id and team id of the submit profile
let eas = {};
try {
  eas = JSON.parse(readFileSync('eas.json', 'utf8'));
} catch {
  // no eas.json: nothing more to mask
}
const submit = Object.values(eas.submit ?? {}).flatMap((p) => [p?.ios?.ascAppId, p?.ios?.appleTeamId, p?.ios?.appleId]);
const vals = [...submit, c.name, c.slug, c.owner, c.scheme, c.ios?.bundleIdentifier, c.android?.package, c.extra?.eas?.projectId, c.ios?.appleTeamId, c.updates?.url]
  .flat().filter((v) => typeof v === 'string' && v.length >= 3);
for (const v of new Set(vals)) console.log(`::add-mask::${v}`);
console.log(`masked ${new Set(vals).size} identifiers`);
