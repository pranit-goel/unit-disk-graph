// UI state of the editor -- the browser counterpart of the attributes and
// non-mathematical methods of graph_editor.GraphEditor.
import { Graph, View, graphSignature, type Point } from './graph'
import type { Match } from './api'

export type Mode = 'Move' | 'Add vertex' | 'Add edge' | 'Delete vertex' | 'Delete edge' | 'Select'

export class EditorState {
  G = new Graph()
  positions = new Map<number, Point>()
  nextNode = 0
  unitLength = 100

  mode: Mode = 'Move'
  selected: number | null = null
  dragging: number | null = null
  moved = false
  dragStart: Point | null = null

  // canvases 1 and 2 share one view; the UDG window has its own
  viewMain = new View()
  viewUdg = new View()
  udgViewReady = false
  mainSize: Point = [400, 500]

  udgRunning = false
  udgLayout: Map<number, Point> | null = null // unit coordinates
  udgSnapshot: string | null = null
  udgOpen = false

  selVertices = new Set<number>()
  highlight = new Set<number>()
  matches: Match[] = []
  checked = false
  matchSummary = 'No check run yet.'
  forbidRunning = false
  forbidSnapshot: string | null = null
  forbidOpen = false

  status = 'Mode: Move'

  signature() {
    return graphSignature(this.G)
  }

  graphBody() {
    return { nodes: this.G.nodes(), edges: this.G.edges() }
  }

  setMode(mode: Mode) {
    this.mode = mode
    this.selected = null
    this.dragging = null
    this.dragStart = null
    this.moved = false
    this.status = `Mode: ${mode}`
  }

  cancelSelection() {
    this.selected = null
    this.selVertices.clear()
  }

  /** refresh(): structural edits make a UDG realization and a check result stale. */
  refresh() {
    this.udgLayout = null
    for (const v of [...this.selVertices]) if (!this.G.has(v)) this.selVertices.delete(v)
    if (this.checked) {
      this.checked = false
      this.highlight = new Set()
      this.matches = []
      this.matchSummary = 'The graph was edited; run the check again.'
    }
  }

  addNode(x: number, y: number) {
    const node = this.nextNode++
    this.G.addNode(node)
    this.positions.set(node, [x, y])
    this.refresh()
  }

  addEdge(u: number, v: number) {
    if (u !== v) this.G.addEdge(u, v)
    this.refresh()
  }

  deleteNode(node: number) {
    this.G.removeNode(node)
    this.positions.delete(node)
    this.selected = null
    this.refresh()
  }

  deleteEdge(u: number, v: number) {
    if (this.G.hasEdge(u, v)) this.G.removeEdge(u, v)
    this.selected = null
    this.refresh()
  }

  findNode(sx: number, sy: number): number | null {
    for (const [node, [wx, wy]] of this.positions) {
      const [x, y] = this.viewMain.toScreen(wx, wy)
      if (Math.hypot(sx - x, sy - y) <= 18) return node
    }
    return null
  }

  handleEdgeSelection(node: number) {
    if (this.selected === null) {
      this.selected = node
      this.status = `Mode: Add edge | First vertex: ${node}`
    } else {
      if (this.selected !== node) this.addEdge(this.selected, node)
      this.selected = null
      this.status = 'Mode: Add edge'
    }
  }

  handleEdgeDeletion(node: number) {
    if (this.selected === null) {
      this.selected = node
      this.status = `Mode: Delete edge | First vertex: ${node}`
    } else {
      if (this.selected !== node) this.deleteEdge(this.selected, node)
      this.selected = null
      this.status = 'Mode: Delete edge'
    }
  }

  resetViewState() {
    this.selected = null
    this.dragging = null
    this.dragStart = null
    this.moved = false
    this.selVertices = new Set()
    this.viewMain.reset()
  }

  clearGraph() {
    this.G.clear()
    this.positions = new Map()
    this.nextNode = 0
    this.resetViewState()
    this.refresh()
    this.status = 'Graph cleared'
  }

  /** append_graph: add vertices 0..n-1 (new ids continue from nextNode) at the visible centre. */
  appendGraph(n: number, edges: [number, number][], layout: Point[] | null, what: string) {
    let [w, h] = this.mainSize
    if (w < 100 || h < 100) [w, h] = [400, 500]
    const [cx, cy] = this.viewMain.toWorld(w / 2, h / 2)
    if (layout === null) {
      const r = Math.max(30, Math.min(w, h) / (2 * this.viewMain.zoom) - 40)
      layout = Array.from({ length: n }, (_, i): Point =>
        n > 1
          ? [r * Math.cos((2 * Math.PI * i) / n - Math.PI / 2), r * Math.sin((2 * Math.PI * i) / n - Math.PI / 2)]
          : [0, 0],
      )
    }
    const xs = layout.map((p) => p[0])
    const ys = layout.map((p) => p[1])
    const mx = (Math.min(...xs) + Math.max(...xs)) / 2
    const my = (Math.min(...ys) + Math.max(...ys)) / 2
    const ids: number[] = []
    for (let i = 0; i < n; i++) {
      const v = this.nextNode++
      ids.push(v)
      this.G.addNode(v)
      this.positions.set(v, [cx + layout[i][0] - mx, cy + layout[i][1] - my])
    }
    for (const [a, b] of edges) this.G.addEdge(ids[a], ids[b])
    this.selected = null
    this.selVertices = new Set()
    this.dragging = null
    this.refresh()
    this.status = `${what}: added ${n} vertices and ${edges.length} edges`
  }

  addCompleteGraph(n: number) {
    const edges: [number, number][] = []
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) edges.push([i, j])
    this.appendGraph(n, edges, null, 'Complete graph')
  }

  addCompleteBipartite(m: number, n: number) {
    const gap = 60
    const layout: Point[] = [
      ...Array.from({ length: m }, (_, i): Point => [0, i * gap]),
      ...Array.from({ length: n }, (_, j): Point => [200, j * gap]),
    ]
    const edges: [number, number][] = []
    for (let i = 0; i < m; i++) for (let j = 0; j < n; j++) edges.push([i, m + j])
    this.appendGraph(m + n, edges, layout, 'Complete bipartite graph')
  }

  makeComplement() {
    let vs = [...this.selVertices].filter((v) => this.G.has(v))
    if (vs.length === 0) vs = this.G.nodes()
    if (vs.length < 2) {
      this.status = 'Complement: need at least 2 vertices'
      return
    }
    const inSet = new Set(vs)
    const key = (u: number, v: number) => (u < v ? `${u}-${v}` : `${v}-${u}`)
    const old = new Set<string>()
    for (const [u, v] of this.G.edges()) {
      if (inSet.has(u) && inSet.has(v)) {
        old.add(key(u, v))
        this.G.removeEdge(u, v)
      }
    }
    for (let i = 0; i < vs.length; i++)
      for (const v of vs.slice(i + 1)) if (!old.has(key(vs[i], v))) this.G.addEdge(vs[i], v)
    this.refresh()
    this.status = `Complement taken on ${vs.length} vertices`
  }

  makeRandomGraph(n: number, p: number) {
    const edges: [number, number][] = []
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) if (Math.random() < p) edges.push([i, j])
    this.appendGraph(n, edges, null, 'Random graph')
    this.status = `Random graph: ${n} vertices, ${this.G.numberOfEdges()} edges (p = ${p})`
  }
}
