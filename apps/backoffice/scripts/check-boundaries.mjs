import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const DEFAULT_SOURCE_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../src')
const SOURCE_FILE_PATTERN = /\.(?:ts|tsx|js|jsx|mjs|cjs)$/
const TEST_FILE_PATTERN = /\.(?:test|spec)\.(?:ts|tsx|js|jsx|mjs|cjs)$/

const REACT_MODULES = ['react', 'react-dom']
const FETCH_MODULES = ['axios', 'node-fetch', 'cross-fetch', 'whatwg-fetch']
const BROWSER_GLOBALS = [
  'window',
  'document',
  'localStorage',
  'sessionStorage',
  'navigator',
  'fetch',
  'XMLHttpRequest',
  'FormData',
  'URLSearchParams',
  'FileReader',
  'WebSocket',
  'EventSource',
  'location',
  'history',
]

const BROWSER_API_PATTERN = new RegExp(`\\b(?:${BROWSER_GLOBALS.join('|')})\\b`)
const DOMAIN_FORBIDDEN_LAYERS = ['application', 'interfaces', 'pages', 'components', 'infrastructure', 'app']
const APPLICATION_FORBIDDEN_LAYERS = ['interfaces', 'pages', 'components', 'infrastructure', 'app']
const ROOT_FORBIDDEN_FILES = ['App.tsx', 'main.tsx']

function toPosix(pathValue) {
  return pathValue.split(sep).join('/')
}

function layerOf(filePath) {
  if (filePath.startsWith('domain/')) return 'domain'
  if (filePath.startsWith('application/')) return 'application'
  if (
    filePath.startsWith('interfaces/') ||
    filePath.startsWith('pages/') ||
    filePath.startsWith('components/')
  ) {
    return 'presentation'
  }
  return 'other'
}

function importSources(content) {
  const sources = new Set()
  const patterns = [
    /\bfrom\s*['"]([^'"]+)['"]/g,
    /\bimport\s*['"]([^'"]+)['"]/g,
    /\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)/g,
    /\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)/g,
  ]
  for (const pattern of patterns) {
    for (const match of content.matchAll(pattern)) {
      sources.add(match[1])
    }
  }
  return [...sources]
}

function resolveRelativeImport(filePath, specifier) {
  if (!specifier.startsWith('.')) return null
  const segments = filePath.split('/')
  segments.pop()
  for (const part of specifier.split('/')) {
    if (part === '' || part === '.') continue
    if (part === '..') segments.pop()
    else segments.push(part)
  }
  return segments.join('/')
}

function isUnder(resolvedPath, layer) {
  return resolvedPath === layer || resolvedPath.startsWith(`${layer}/`)
}

function isModuleOrSubpath(source, moduleName) {
  return source === moduleName || source.startsWith(`${moduleName}/`)
}

function lineNumberAt(content, index) {
  return content.slice(0, index).split('\n').length
}

export function collectSourceFiles(sourceRoot) {
  if (!existsSync(sourceRoot) || !statSync(sourceRoot).isDirectory()) {
    throw new Error(`Source root not found: ${sourceRoot}`)
  }
  const files = []
  function walk(currentDir) {
    for (const entry of readdirSync(currentDir, { withFileTypes: true }).sort((left, right) =>
      left.name.localeCompare(right.name),
    )) {
      const absolutePath = join(currentDir, entry.name)
      if (entry.isDirectory()) {
        walk(absolutePath)
      } else if (
        entry.isFile() &&
        SOURCE_FILE_PATTERN.test(entry.name) &&
        !TEST_FILE_PATTERN.test(entry.name)
      ) {
        files.push({
          path: toPosix(relative(sourceRoot, absolutePath)),
          content: readFileSync(absolutePath, 'utf8'),
        })
      }
    }
  }
  walk(sourceRoot)
  return files
}

export function findBoundaryViolations(files) {
  const violations = []

  function report(file, rule, detail) {
    violations.push({ file, rule, detail })
  }

  for (const file of files) {
    const layer = layerOf(file.path)
    if (layer === 'other') continue
    const sources = importSources(file.content)

    for (const source of sources) {
      const resolved = resolveRelativeImport(file.path, source)

      if (layer === 'domain' || layer === 'application') {
        if (REACT_MODULES.some((moduleName) => isModuleOrSubpath(source, moduleName))) {
          report(file.path, 'no-react', `imports React module "${source}"`)
        }
        if (FETCH_MODULES.some((moduleName) => isModuleOrSubpath(source, moduleName))) {
          report(file.path, 'no-fetch-library', `imports fetch library "${source}"`)
        }

        if (resolved) {
          if (isUnder(resolved, 'infrastructure')) {
            report(
              file.path,
              'no-infrastructure',
              `imports "${source}" (resolves to ${resolved})`,
            )
          }
          const forbiddenLayers =
            layer === 'domain' ? DOMAIN_FORBIDDEN_LAYERS : APPLICATION_FORBIDDEN_LAYERS
          const blockedLayer = forbiddenLayers.find(
            (candidate) => candidate !== 'infrastructure' && isUnder(resolved, candidate),
          )
          if (blockedLayer) {
            report(
              file.path,
              'layer-direction',
              `imports "${source}" (resolves into ${blockedLayer})`,
            )
          } else if (ROOT_FORBIDDEN_FILES.includes(resolved)) {
            report(
              file.path,
              'layer-direction',
              `imports composition root "${source}"`,
            )
          }
        } else if (
          source.includes('infrastructure/') ||
          source.startsWith('infrastructure') ||
          source.includes('/infrastructure')
        ) {
          report(file.path, 'no-infrastructure', `imports "${source}"`)
        }
      } else if (layer === 'presentation') {
        if (resolved && isUnder(resolved, 'infrastructure')) {
          report(
            file.path,
            'presentation-no-infrastructure',
            `imports "${source}" (resolves to ${resolved})`,
          )
        } else if (
          !source.startsWith('.') &&
          (source.includes('infrastructure/') || source.includes('/infrastructure'))
        ) {
          report(file.path, 'presentation-no-infrastructure', `imports "${source}"`)
        }
      }
    }

    if (layer === 'domain' || layer === 'application') {
      const browserMatch = file.content.match(BROWSER_API_PATTERN)
      if (browserMatch && browserMatch.index !== undefined) {
        report(
          file.path,
          'no-browser-apis',
          `uses browser/fetch API "${browserMatch[0]}" on line ${lineNumberAt(
            file.content,
            browserMatch.index,
          )}`,
        )
      }
    }
  }

  return violations
}

function main() {
  const requestedRoot = process.argv[2]
  const sourceRoot = requestedRoot ? resolve(requestedRoot) : DEFAULT_SOURCE_ROOT
  let files
  try {
    files = collectSourceFiles(sourceRoot)
  } catch (error) {
    console.error(error instanceof Error ? error.message : String(error))
    process.exitCode = 1
    return
  }
  const violations = findBoundaryViolations(files)
  if (violations.length === 0) {
    console.log(`Layer boundaries OK (${files.length} source files checked).`)
    return
  }
  console.error(`Layer boundary violations (${violations.length}):`)
  for (const violation of violations) {
    console.error(`- ${violation.file}: [${violation.rule}] ${violation.detail}`)
  }
  process.exitCode = 1
}

const entryPoint = process.argv[1] ? resolve(process.argv[1]) : ''
if (entryPoint === fileURLToPath(import.meta.url)) {
  main()
}
