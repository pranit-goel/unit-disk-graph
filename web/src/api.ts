// Thin client for server.py. Every call goes to the existing Python code.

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
  forbiddenList: () => call<StorePayload>('GET', '/forbidden'),
  forbiddenAdd: (name: string, g: GraphBody) =>
    call<StorePayload & { ok: boolean; message: string }>('POST', '/forbidden', { name, ...g }),
  forbiddenRename: (index: number, name: string) =>
    call<StorePayload>('PATCH', `/forbidden/${index}`, { name }),
  forbiddenRemove: (index: number) => call<StorePayload>('DELETE', `/forbidden/${index}`),
  forbiddenCheck: (g: GraphBody) =>
    call<{ matches: Match[]; truncated: string[] }>('POST', '/forbidden/check', g),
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
