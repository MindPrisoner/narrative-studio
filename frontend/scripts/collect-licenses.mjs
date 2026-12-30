import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const lock = JSON.parse(fs.readFileSync(path.join(root, 'package-lock.json'), 'utf8'))
const sections = ['Narrative Studio frontend third-party licenses']
for (const [location, dependency] of Object.entries(lock.packages)) {
  if (!location || dependency.dev) continue
  const directory = path.resolve(root, location)
  if (!directory.startsWith(path.join(root, 'node_modules') + path.sep)) {
    throw new Error('Unexpected dependency path: ' + location)
  }
  if (!fs.existsSync(directory) && dependency.optional) continue
  const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'package.json'), 'utf8'))
  const files = fs.readdirSync(directory, { withFileTypes: true })
    .filter(entry => entry.isFile() && /^(licen[cs]e|copying|notice)([._-]|$)/i.test(entry.name))
    .map(entry => entry.name).sort()
  if (!files.length) throw new Error('Missing license file for ' + manifest.name)
  sections.push([
    '='.repeat(72),
    manifest.name + ' ' + manifest.version,
    'License: ' + (manifest.license || dependency.license || 'See accompanying files'),
    ...files.map(file => '\n--- ' + file + ' ---\n' + fs.readFileSync(path.join(directory, file), 'utf8')),
  ].join('\n'))
}
fs.writeFileSync(path.join(root, 'dist', 'THIRD_PARTY_LICENSES.txt'), sections.join('\n\n') + '\n')
