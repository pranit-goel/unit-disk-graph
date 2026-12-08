// Thin client for server.py. User-owned forbidden graphs stay in this browser.

import shippedDefaults from './defaultForbiddenGraphs'

const BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')

export type IdPoint = { id: number; x: number; y: number }
export type ForbiddenItem = { name: string; n: number; edges: [number, number][] }
export type StorePayload = { items: ForbiddenItem[]; load_error: string | null }
export type Match = { item: number; name: string; vertices: number[] }
export type UdgStatus = 'UDG' | 'NOT_UDG' | 'INCONCLUSIVE' | 'TIMEOUT' | 'ERROR'

export type EditorConfig = {
  UDG_INITIAL_K: number
  UDG_LEVELS: number
  UDG_TIME_LIMIT: number
  RANDOM_EDGE_PROB: number
  RANDOM_MAX_VERTICES: number
  DISK_RADIUS_FACTOR: number
  DISK_RGB: [number, number, number]
  DISK_ALPHA: number
  DISK_OUTLINE: string
}

export type GraphBody = { nodes: number[]; edges: [number, number][] }
const FORBIDDEN_STORAGE_KEY = 'unit-disk-graph.forbidden.v1'

function readForbidden(): ForbiddenItem[] {
  try {
    const raw = localStorage.getItem(FORBIDDEN_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) throw new Error('Saved forbidden graph list is not a list.')
    return parsed as ForbiddenItem[]
  } catch (e) {
    if (e instanceof SyntaxError) throw new Error('Saved forbidden graph list is damaged. Export or clear browser site data to reset it.')
    throw e
  }
}

function writeForbidden(items: ForbiddenItem[]) {
  try {
    localStorage.setItem(FORBIDDEN_STORAGE_KEY, JSON.stringify(items))
  } catch {
    throw new Error('Could not save the forbidden graph list in this browser. Export the list or free browser storage space.')
  }
}

function mergeLists(defaults: ForbiddenItem[], personal: ForbiddenItem[]) {
  const result = [...defaults]
  for (const item of personal) {
    const key = JSON.stringify({ n: item.n, edges: item.edges })
    if (!result.some((existing) => JSON.stringify({ n: existing.n, edges: existing.edges }) === key))
      result.push(item)
  }
  return result
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error(`Python API unreachable at ${BASE || window.location.origin}/api (is server.py running?)`)
  }
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }))
  if (!res.ok) throw new Error(data.error ?? `HTTP ${res.status}`)
  return data as T
}

export const api = {
  config: () => call<EditorConfig>('GET', '/config'),
  makeUdg: (g: GraphBody) =>
    call<{ status: UdgStatus; message: string; positions: IdPoint[] | null }>('POST', '/udg/make', g),
  placeCentered: (layout: IdPoint[], unit_px: number, center: [number, number] = [0, 0]) =>
    call<{ positions: IdPoint[] }>('POST', '/udg/place', { layout, unit_px, center }),
  forbiddenList: async (): Promise<StorePayload> => {
    const saved = localStorage.getItem(FORBIDDEN_STORAGE_KEY)
    if (saved !== null) return { items: readForbidden(), load_error: null }
    // Seed every browser from the shipped defaults and preserve any personal
    // graphs that were still available from the previous server-side store.
    let personal: ForbiddenItem[] = []
    try {
      personal = (await call<StorePayload>('GET', '/forbidden')).items
    } catch {
      // The old store may already be unavailable on a serverless deployment.
    }
    const items = mergeLists(shippedDefaults.forbidden as unknown as ForbiddenItem[], personal)
    writeForbidden(items)
    return { items, load_error: null }
  },
  forbiddenAdd: async (name: string, g: GraphBody): Promise<StorePayload & { ok: boolean; message: string }> => {
    const order = [...new Set(g.nodes)].sort((a, b) => a - b)
    if (!order.length) return { items: readForbidden(), load_error: null, ok: false, message: 'The graph has no vertices.' }
    const index = new Map(order.map((v, i) => [v, i]))
    const edges = [...new Set(g.edges
      .filter(([u, v]) => u !== v && index.has(u) && index.has(v))
      .map(([u, v]) => {
        const a = index.get(u)!, b = index.get(v)!
        return a < b ? `${a},${b}` : `${b},${a}`
      }))].map((edge) => edge.split(',').map(Number) as [number, number]).sort((a, b) => a[0] - b[0] || a[1] - b[1])
    const items = readForbidden()
    const duplicate = items.find((item) => item.n === order.length && JSON.stringify(item.edges) === JSON.stringify(edges))
    if (duplicate) return { items, load_error: null, ok: false, message: `Already in the list (as '${duplicate.name}').` }
    const item = { name: name.trim() || `Graph ${items.length + 1}`, n: order.length, edges }
    const next = [...items, item]
    writeForbidden(next)
    return { items: next, load_error: null, ok: true, message: `Added '${item.name}' (${item.n} vertices, ${edges.length} edges).` }
  },
  forbiddenRename: async (index: number, name: string): Promise<StorePayload> => {
    const items = readForbidden()
    if (items[index] && name.trim()) items[index] = { ...items[index], name: name.trim() }
    writeForbidden(items)
    return { items, load_error: null }
  },
  forbiddenRemove: async (index: number): Promise<StorePayload> => {
    const items = readForbidden()
    items.splice(index, 1)
    writeForbidden(items)
    return { items, load_error: null }
  },
  forbiddenImport: async (items: ForbiddenItem[]): Promise<StorePayload> => {
    writeForbidden(items)
    return { items, load_error: null }
  },
  forbiddenCheck: (g: GraphBody, items: ForbiddenItem[]) =>
    call<{ matches: Match[]; truncated: string[] }>('POST', '/forbidden/check', { ...g, items }),
  serialize: (nodes: IdPoint[], edges: [number, number][], unit_length: number, next_node: number) =>
    call<unknown>('POST', '/graph/serialize', { nodes, edges, unit_length, next_node }),
  parse: (data: unknown) =>
    call<{
      nodes: number[]
      edges: [number, number][]
      positions: IdPoint[]
      unit_length: number
      next_node: number
    }>('POST', '/graph/parse', { data }),
}

