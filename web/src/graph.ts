// Browser-side editor state. Mirrors the data the Tkinter GraphEditor keeps
// (a networkx.Graph, positions, next_node) so iteration order, and therefore
// the info-bar text, matches the desktop app.

export type Point = [number, number]

/** Minimal undirected graph with networkx.Graph insertion-order semantics. */
export class Graph {
  adj = new Map<number, Map<number, true>>()

  addNode(v: number) {
    if (!this.adj.has(v)) this.adj.set(v, new Map())
  }
  addEdge(u: number, v: number) {
    if (u === v) return
    this.addNode(u)
    this.addNode(v)
    this.adj.get(u)!.set(v, true)
    this.adj.get(v)!.set(u, true)
  }
  removeNode(v: number) {
    const nbrs = this.adj.get(v)
    if (!nbrs) return
    for (const u of nbrs.keys()) this.adj.get(u)!.delete(v)
    this.adj.delete(v)
  }
  removeEdge(u: number, v: number) {
    this.adj.get(u)?.delete(v)
    this.adj.get(v)?.delete(u)
  }
  hasEdge(u: number, v: number) {
    return this.adj.get(u)?.has(v) ?? false
  }
  has(v: number) {
    return this.adj.has(v)
  }
  nodes(): number[] {
    return [...this.adj.keys()]
  }
  neighbors(v: number): number[] {
    return [...(this.adj.get(v)?.keys() ?? [])]
  }
  /** Same order as networkx Graph.edges(). */
  edges(): [number, number][] {
    const out: [number, number][] = []
    const seen = new Set<number>()
    for (const [n, nbrs] of this.adj) {
      for (const nbr of nbrs.keys()) if (!seen.has(nbr)) out.push([n, nbr])
      seen.add(n)
    }
    return out
  }
  numberOfNodes() {
    return this.adj.size
  }
  numberOfEdges() {
    return this.edges().length
  }
  clear() {
    this.adj.clear()
  }
}

/** Port of canvas_view.View: screen = world * zoom + pan. */
export const MIN_ZOOM = 0.1
export const MAX_ZOOM = 10.0
export const WHEEL_STEP = 1.1

export class View {
  zoom = 1
  panX = 0
  panY = 0
  reset() {
    this.zoom = 1
    this.panX = 0
    this.panY = 0
  }
  toScreen(x: number, y: number): Point {
    return [x * this.zoom + this.panX, y * this.zoom + this.panY]
  }
  toWorld(sx: number, sy: number): Point {
    return [(sx - this.panX) / this.zoom, (sy - this.panY) / this.zoom]
  }
  zoomAt(sx: number, sy: number, factor: number) {
    const newZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, this.zoom * factor))
    const real = newZoom / this.zoom
    this.panX = sx - (sx - this.panX) * real
    this.panY = sy - (sy - this.panY) * real
    this.zoom = newZoom
  }
  panBy(dx: number, dy: number) {
    this.panX += dx
    this.panY += dy
  }
  centerWorldOrigin(width: number, height: number, topMargin = 0) {
    this.zoom = 1
    this.panX = width / 2
    this.panY = topMargin + (height - topMargin) / 2
  }
}

/** Vertices and edges independent of positions (graph_signature). */
export function graphSignature(G: Graph): string {
  const nodes = G.nodes().sort((a, b) => a - b).join(',')
  const edges = G.edges()
    .map(([u, v]) => (u < v ? `${u}-${v}` : `${v}-${u}`))
    .sort()
    .join(',')
  return `${nodes}|${edges}`
}

const pyList = (xs: number[]) => `[${xs.join(', ')}]`
export const formatVertices = (G: Graph) => `V = ${pyList(G.nodes())}`
export const formatEdges = (G: Graph) =>
  `E = [${G.edges().map(([u, v]) => `(${u}, ${v})`).join(', ')}]`
export const formatAdjacency = (G: Graph) =>
  G.nodes().map((n) => `${n}: ${pyList(G.neighbors(n))}`).join('\n')
