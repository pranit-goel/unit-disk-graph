import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { api, type EditorConfig, type ForbiddenItem } from './api'
import { EditorState, type Mode } from './editor'
import type { Point } from './graph'
import { Dialog, type DialogRequest } from './components/Dialog'
import { DistancePanel, OriginalPanel } from './components/GraphPanels'
import { UdgWindow } from './components/UdgWindow'
import { ForbiddenWindow } from './components/ForbiddenWindow'
import { InfoBar, Toolbar, UnitSlider } from './components/Chrome'

// Used only until /api/config answers; the values come from GraphEditor.
const FALLBACK_CONFIG: EditorConfig = {
  UDG_INITIAL_K: 1,
  UDG_LEVELS: 4,
  UDG_TIME_LIMIT: 10,
  RANDOM_EDGE_PROB: 0.5,
  RANDOM_MAX_VERTICES: 60,
  DISK_RADIUS_FACTOR: 0.5,
  DISK_RGB: [22, 163, 74],
  DISK_ALPHA: 0.1,
  DISK_OUTLINE: '#86efac',
}

type Ask = {
  message: (title: string, text: string, tone?: 'info' | 'warning' | 'error') => Promise<void>
  confirm: (title: string, text: string) => Promise<boolean>
  string: (title: string, text: string, initial?: string) => Promise<string | null>
  integer: (title: string, text: string, min: number, max: number) => Promise<number | null>
}

export default function App() {
  const ed = useRef(new EditorState()).current
  const [version, rerender] = useReducer((x: number) => x + 1, 0)
  const [config, setConfig] = useState(FALLBACK_CONFIG)
  const [items, setItems] = useState<ForbiddenItem[]>([])
  const [apiError, setApiError] = useState<string | null>(null)
  const [dialogs, setDialogs] = useState<DialogRequest[]>([])
  const [selectedItem, setSelectedItem] = useState<number | null>(null)
  const [selectedMatch, setSelectedMatch] = useState<number | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  const push = useCallback((req: DialogRequest) => setDialogs((d) => [...d, req]), [])
  const ask: Ask = {
    message: (title, text, tone) => new Promise((resolve) => push({ kind: 'message', title, text, tone, resolve })),
    confirm: (title, text) => new Promise((resolve) => push({ kind: 'confirm', title, text, resolve })),
    string: (title, text, initial) => new Promise((resolve) => push({ kind: 'string', title, text, initial, resolve })),
    integer: (title, text, min, max) => new Promise((resolve) => push({ kind: 'integer', title, text, min, max, resolve })),
  }

  useEffect(() => {
    api
      .config()
      .then(setConfig)
      .catch((e: Error) => setApiError(e.message))
    api
      .forbiddenList()
      .then((s) => {
        setItems(s.items)
        if (s.load_error) push({ kind: 'message', title: 'Forbidden graphs', text: s.load_error, tone: 'warning', resolve: () => {} })
      })
      .catch((e: Error) => setApiError(e.message))
  }, [push])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && dialogs.length === 0) {
        ed.cancelSelection()
        rerender()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [ed, dialogs.length])

  const run = async (fn: () => Promise<void> | void) => {
    try {
      await fn()
    } catch (e) {
      await ask.message('Python API error', (e as Error).message, 'error')
    }
    rerender()
  }

  const setMode = (mode: Mode) => {
    ed.setMode(mode)
    rerender()
  }

  // ------------------------------------------------------------- Make UDG
  const makeUdg = () =>
    run(async () => {
      if (ed.udgRunning) return
      if (ed.G.numberOfNodes() === 0) return void (ed.status = 'Make UDG: the graph is empty')
      if (ed.udgLayout) {
        ed.udgOpen = true
        ed.status = 'Make UDG: showing the realization already found'
        return
      }
      if (items.length) {
        const matches = await api
          .forbiddenCheck(ed.graphBody())
          .then((r) => r.matches)
          .catch(() => [])
        if (matches.length) {
          const names = [...new Set(matches.map((m) => m.name))].sort()
          const ok = await ask.confirm(
            'Forbidden graph found',
            `Forbidden graph found: ${names.join(', ')}.\n\nDo you want to proceed with Make UDG?`,
          )
          if (!ok) return void (ed.status = 'Make UDG cancelled (forbidden graph found)')
        }
      }
      ed.udgSnapshot = ed.signature()
      ed.udgRunning = true
      ed.status = `Make UDG: running classifier (up to ${config.UDG_TIME_LIMIT}s)...`
      rerender()
      let result
      try {
        result = await api.makeUdg(ed.graphBody())
      } finally {
        ed.udgRunning = false
      }
      const { status, positions, message } = result
      if (status === 'UDG' && positions) {
        if (ed.signature() !== ed.udgSnapshot) {
          ed.status = 'Make UDG: the graph was edited while the classifier ran; result discarded, press Make UDG again'
          return
        }
        ed.udgLayout = new Map(positions.map((p) => [p.id, [p.x, p.y] as Point]))
        ed.udgViewReady = false
        ed.udgOpen = true
        ed.status = `Make UDG: ${message}`
      } else if (status === 'NOT_UDG') {
        ed.status = 'Make UDG: not a unit disk graph'
        rerender()
        await ask.message('Not a unit disk graph', message, 'info')
      } else if (status === 'INCONCLUSIVE' || status === 'TIMEOUT') {
        ed.status = `Make UDG: ${status.toLowerCase()}`
        rerender()
        await ask.message('No answer', message, 'warning')
      } else {
        ed.status = 'Make UDG: error'
        rerender()
        await ask.message('Make UDG failed', message, 'error')
      }
    })

  const fitGraphToUdg = () =>
    run(async () => {
      const layout = ed.udgLayout
      if (!layout) return void (ed.status = "Fit graph to UDG: no UDG realization yet, press 'Make UDG' first")
      const nodes = ed.G.nodes()
      if (layout.size !== nodes.length || nodes.some((v) => !layout.has(v)))
        return void (ed.status = 'Fit graph to UDG: realization is out of date')
      const unitPx = ed.unitLength
      if (unitPx < 1) return void (ed.status = 'Fit graph to UDG: the unit distance is 0, raise the slider first')
      let [w, h] = ed.mainSize
      if (w < 100 || h < 100) [w, h] = [400, 500]
      const center = ed.viewMain.toWorld(w / 2, h / 2)
      const r = await api.placeCentered(
        [...layout].map(([id, [x, y]]) => ({ id, x, y })),
        unitPx,
        center,
      )
      const world = new Map(r.positions.map((p) => [p.id, [p.x, p.y] as Point]))
      ed.positions = new Map(nodes.map((v) => [v, world.get(v)!]))
      ed.status = `Fit graph to UDG: vertices moved to the centre of the view (unit distance ${unitPx.toFixed(0)} px); zoom out if it is larger than the canvas`
    })

  // ------------------------------------------------------ Forbidden graphs
  const openForbidden = () => {
    ed.forbidOpen = true
    rerender()
  }

  const checkForbidden = () =>
    run(async () => {
      if (ed.forbidRunning) return
      ed.forbidOpen = true
      if (!items.length) {
        rerender()
        return ask.message('Forbidden graphs', 'The list is empty. Add a forbidden graph first.')
      }
      if (ed.G.numberOfNodes() === 0) return void (ed.status = 'Forbidden graphs: the current graph is empty')
      ed.forbidSnapshot = ed.signature()
      ed.forbidRunning = true
      ed.status = 'Checking for forbidden induced subgraphs...'
      rerender()
      let result
      try {
        result = await api.forbiddenCheck(ed.graphBody())
      } catch (e) {
        ed.status = 'Forbidden graphs: check failed'
        rerender()
        return ask.message('Check failed', (e as Error).message, 'error')
      } finally {
        ed.forbidRunning = false
      }
      if (ed.signature() !== ed.forbidSnapshot) {
        ed.status = 'Forbidden graphs: the graph was edited during the check; result discarded, check again'
        return
      }
      const { matches, truncated } = result
      ed.matches = matches
      ed.checked = true
      ed.highlight = new Set(matches[0]?.vertices ?? [])
      if (matches.length) {
        const counts = new Map<string, number>()
        for (const m of matches) counts.set(m.name, (counts.get(m.name) ?? 0) + 1)
        const found = [...counts].map(([name, c]) => `${name} x${c}`).join(', ')
        let summary = `Contains forbidden induced subgraphs: ${found}. The first occurrence is shown in red.`
        if (truncated.length) summary += ` (Occurrence list capped for: ${truncated.join(', ')}.)`
        ed.matchSummary = summary
        ed.status = `Forbidden graphs: found ${found}`
        setSelectedMatch(0)
      } else {
        ed.matchSummary = `No forbidden induced subgraph found (${items.length} graph(s) checked).`
        ed.status = 'Forbidden graphs: none found'
        setSelectedMatch(null)
      }
    })

  const addForbidden = async (nodes: number[], edges: [number, number][]) => {
    const name = await ask.string('Name', 'Name for this forbidden graph:', `Graph ${items.length + 1}`)
    if (name === null) return
    const r = await api.forbiddenAdd(name, { nodes, edges })
    setItems(r.items)
    if (r.ok) setSelectedItem(r.items.length - 1)
    else await ask.message('Not added', r.message)
    ed.status = `Forbidden graphs: ${r.message}`
  }

  const addForbiddenWhole = () =>
    run(async () => {
      if (ed.G.numberOfNodes() === 0) return ask.message('Nothing to add', 'The current graph is empty.')
      await addForbidden(ed.G.nodes(), ed.G.edges())
    })

  const addForbiddenSelected = () =>
    run(async () => {
      if (!ed.selVertices.size)
        return ask.message(
          'Nothing selected',
          "Choose the 'Select' mode in the toolbar, click the vertices you want, then press this button again.",
        )
      // induced subgraph on the selected vertices, in graph order
      const nodes = ed.G.nodes().filter((v) => ed.selVertices.has(v))
      const edges = ed.G.edges().filter(([u, v]) => ed.selVertices.has(u) && ed.selVertices.has(v))
      await addForbidden(nodes, edges)
    })

  const renameForbidden = () =>
    run(async () => {
      if (selectedItem === null) return
      const name = await ask.string('Rename', 'New name:', items[selectedItem].name)
      if (name === null) return
      setItems((await api.forbiddenRename(selectedItem, name)).items)
    })

  const deleteForbidden = () =>
    run(async () => {
      if (selectedItem === null) return
      if (!(await ask.confirm('Delete', `Delete '${items[selectedItem].name}' from the list?`))) return
      setItems((await api.forbiddenRemove(selectedItem)).items)
      setSelectedItem(null)
    })

  const selectMatch = (i: number) => {
    const m = ed.matches[i]
    if (!m) return
    setSelectedMatch(i)
    ed.highlight = new Set(m.vertices)
    ed.status = `Highlighted ${m.name}: vertices [${m.vertices.join(', ')}]`
    rerender()
  }

  const clearHighlight = () => {
    ed.highlight = new Set()
    setSelectedMatch(null)
    rerender()
  }

  // ---------------------------------------------------- Clear / Save / Load
  const clearGraph = () =>
    run(async () => {
      if (ed.G.numberOfNodes() === 0) return void (ed.status = 'Clear graph: the graph is already empty')
      const ok = await ask.confirm(
        'Clear graph',
        'Remove all vertices and edges? This cannot be undone (use Save graph first to keep a copy).',
      )
      if (ok) ed.clearGraph()
    })

  const saveGraph = () =>
    run(async () => {
      if (ed.G.numberOfNodes() === 0) return void (ed.status = 'Save graph: the graph is empty, nothing to save')
      const nodes = [...ed.positions].map(([id, [x, y]]) => ({ id, x, y }))
      const data = await api.serialize(nodes, ed.G.edges(), ed.unitLength, ed.nextNode)
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' }))
      const a = document.createElement('a')
      a.href = url
      a.download = 'graph.json'
      a.click()
      URL.revokeObjectURL(url)
      ed.status = `Saved ${ed.G.numberOfNodes()} vertices and ${ed.G.numberOfEdges()} edges to graph.json`
    })

  const loadGraphFile = (file: File) =>
    run(async () => {
      let parsed
      try {
        parsed = await api.parse(JSON.parse(await file.text()))
      } catch (e) {
        ed.status = 'Load graph: failed'
        rerender()
        return ask.message('Could not load', (e as Error).message, 'error')
      }
      const order = [...parsed.nodes].sort((a, b) => a - b)
      const index = new Map(order.map((v, i) => [v, i]))
      const pos = new Map(parsed.positions.map((p) => [p.id, [p.x, p.y] as Point]))
      ed.appendGraph(
        order.length,
        parsed.edges.map(([u, v]) => [index.get(u)!, index.get(v)!]),
        order.map((v) => pos.get(v)!),
        'Loaded',
      )
    })

  // ------------------------------------------------ Generators / complement
  const maxN = config.RANDOM_MAX_VERTICES
  const randomGraph = () =>
    run(async () => {
      const n = await ask.integer('Random graph', 'Number of vertices:', 1, maxN)
      if (n !== null) ed.makeRandomGraph(n, config.RANDOM_EDGE_PROB)
    })
  const completeGraph = () =>
    run(async () => {
      const n = await ask.integer('Complete graph', 'Number of vertices:', 1, maxN)
      if (n !== null) ed.addCompleteGraph(n)
    })
  const completeBipartite = () =>
    run(async () => {
      const m = await ask.integer('Complete bipartite graph', 'Size of first part:', 1, maxN)
      if (m === null) return
      const n = await ask.integer('Complete bipartite graph', 'Size of second part:', 1, maxN)
      if (n !== null) ed.addCompleteBipartite(m, n)
    })
  const complement = () => {
    ed.makeComplement()
    rerender()
  }

  const modes: Mode[] = ['Move', 'Add vertex', 'Add edge', 'Delete vertex', 'Delete edge', 'Select']
  const groups = [
    modes.map((m) => ({ label: m, mode: m, onClick: () => setMode(m) })),
    [
      { label: 'Clear graph', onClick: clearGraph },
      { label: 'Save graph', onClick: saveGraph },
      { label: 'Load graph', onClick: () => fileInput.current?.click() },
      { label: 'Random graph', onClick: randomGraph },
      { label: 'Complete graph', onClick: completeGraph },
      { label: 'Complete bipartite', onClick: completeBipartite },
      { label: 'Complement', onClick: complement },
    ],
    [
      { label: ed.udgRunning ? 'Running...' : 'Make UDG', onClick: makeUdg, disabled: ed.udgRunning },
      { label: 'Fit graph to UDG', onClick: fitGraphToUdg },
      { label: 'Forbidden graphs', onClick: openForbidden },
      { label: 'Check forbidden', onClick: checkForbidden, disabled: ed.forbidRunning },
    ],
  ]

  return (
    <div className="app">
      <h1 className="sr-only">Graph Theory Editor</h1>
      <Toolbar groups={groups} mode={ed.mode} />
      <input
        ref={fileInput}
        type="file"
        accept=".json,application/json"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (f) loadGraphFile(f)
        }}
      />
      <UnitSlider
        value={ed.unitLength}
        onChange={(v) => {
          ed.unitLength = v
          rerender()
        }}
      />
      {apiError && (
        <p className="api-error" role="alert">
          {apiError}
        </p>
      )}

      <main className="panels">
        <section className="panel" aria-labelledby="t1">
          <h2 id="t1">Original Graph</h2>
          <OriginalPanel ed={ed} config={config} version={version} rerender={rerender} />
        </section>
        <section className="panel" aria-labelledby="t2">
          <h2 id="t2">Unit Distance Graph</h2>
          <DistancePanel ed={ed} config={config} version={version} rerender={rerender} />
        </section>
      </main>

      <InfoBar G={ed.G} />
      <footer className="status" role="status">
        {ed.status}
      </footer>

      {ed.udgOpen && (
        <UdgWindow
          ed={ed}
          config={config}
          version={version}
          rerender={rerender}
          onClose={() => {
            ed.udgOpen = false
            rerender()
          }}
        />
      )}
      {ed.forbidOpen && (
        <ForbiddenWindow
          ed={ed}
          items={items}
          selectedItem={selectedItem}
          onSelectItem={setSelectedItem}
          selectedMatch={selectedMatch}
          onSelectMatch={selectMatch}
          onAddWhole={addForbiddenWhole}
          onAddSelected={addForbiddenSelected}
          onRename={renameForbidden}
          onDelete={deleteForbidden}
          onClearSelection={() => {
            ed.selVertices = new Set()
            rerender()
          }}
          onCheck={checkForbidden}
          onClearHighlight={clearHighlight}
          onClose={() => {
            ed.forbidOpen = false
            rerender()
          }}
        />
      )}
      {dialogs[0] && <Dialog key={dialogs.length} req={dialogs[0]} onDone={() => setDialogs((d) => d.slice(1))} />}
    </div>
  )
}
