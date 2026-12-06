import { useEffect, useRef } from 'react'
import type { ForbiddenItem } from '../api'
import type { EditorState } from '../editor'
import type { Point } from '../graph'
import { line, prepare, text, vertex } from '../draw'
import { FloatingWindow } from './FloatingWindow'

type Props = {
  ed: EditorState
  items: ForbiddenItem[]
  selectedItem: number | null
  onSelectItem: (i: number | null) => void
  selectedMatch: number | null
  onSelectMatch: (i: number) => void
  onAddWhole: () => void
  onAddSelected: () => void
  onRename: () => void
  onDelete: () => void
  onExport: () => void
  onImport: () => void
  onClearSelection: () => void
  onCheck: () => void
  onClearHighlight: () => void
  onClose: () => void
}

function Preview({ item }: { item: ForbiddenItem | null }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (!ref.current) return
    const { ctx } = prepare(ref.current)
    if (!item) return text(ctx, 'Select a graph to preview it', 135, 95, 'gray', '12px Arial, sans-serif', 'center')
    const [w, h] = [270, 190]
    const [cx, cy, r] = [w / 2, h / 2, Math.min(w, h) / 2 - 26]
    const pos: Point[] = Array.from({ length: item.n }, (_, i) => {
      const a = (2 * Math.PI * i) / item.n - Math.PI / 2
      return item.n > 1 ? [cx + r * Math.cos(a), cy + r * Math.sin(a)] : [cx, cy]
    })
    for (const [u, v] of item.edges) line(ctx, pos[u], pos[v], 'black', 2)
    pos.forEach((p, i) => vertex(ctx, p, String(i), undefined, undefined, 2, 11, 'bold 11px Arial, sans-serif'))
  }, [item])
  return <canvas ref={ref} className="preview" width={270} height={190} aria-label="Forbidden graph preview" />
}

/** The "Forbidden graphs" window (open_forbidden_window). */
export function ForbiddenWindow(p: Props) {
  const { ed, items } = p
  const item = p.selectedItem !== null ? (items[p.selectedItem] ?? null) : null
  const sel = [...ed.selVertices].sort((a, b) => a - b)

  return (
    <FloatingWindow title="Forbidden graphs" width={840} height={620} onClose={p.onClose}>
      <div className="forbid">
        <div className="forbid-left">
          <h3>Saved forbidden graphs</h3>
          <ul className="listbox" role="listbox" aria-label="Saved forbidden graphs">
            {items.map((it, i) => (
              <li key={`${i}-${it.name}`} role="option" aria-selected={i === p.selectedItem}>
                <button type="button" onClick={() => p.onSelectItem(i)}>
                  {`${it.name}   (n=${it.n}, m=${it.edges.length})`}
                </button>
              </li>
            ))}
          </ul>
          <Preview item={item} />
          <div className="row">
            <button type="button" onClick={p.onRename} disabled={item === null}>
              Rename
            </button>
            <button type="button" onClick={p.onDelete} disabled={item === null}>
              Delete
            </button>
          </div>
          <div className="row">
            <button type="button" onClick={p.onExport} disabled={!items.length}>
              Save list to file
            </button>
            <button type="button" onClick={p.onImport}>
              Load list from file
            </button>
          </div>
          <p className="muted">This list is saved only in this browser. Export it to use it in another browser or make a backup.</p>
          <hr />
          <h3>Add to the list</h3>
          <button type="button" onClick={p.onAddWhole}>
            Add whole current graph
          </button>
          <button type="button" onClick={p.onAddSelected}>
            Add selected vertices (induced)
          </button>
          <p className="muted">
            {sel.length
              ? `Selected vertices: [${sel.join(', ')}]`
              : 'No vertices selected (use the Select mode in the toolbar).'}
          </p>
          <div className="row">
            <button type="button" onClick={p.onClearSelection}>
              Clear selection
            </button>
          </div>
        </div>

        <div className="forbid-right">
          <div className="row">
            <button type="button" onClick={p.onCheck} disabled={ed.forbidRunning}>
              {ed.forbidRunning ? 'Checking...' : 'Check current graph'}
            </button>
          </div>
          <p className="summary">{ed.matchSummary}</p>
          <h3>Occurrences (click one to highlight it)</h3>
          <ul className="listbox grow" role="listbox" aria-label="Occurrences">
            {ed.matches.map((m, i) => (
              <li key={i} role="option" aria-selected={i === p.selectedMatch}>
                <button type="button" onClick={() => p.onSelectMatch(i)}>
                  {`${m.name}:  [${m.vertices.join(', ')}]`}
                </button>
              </li>
            ))}
          </ul>
          <div className="row">
            <button type="button" onClick={p.onClearHighlight}>
              Clear highlight
            </button>
          </div>
        </div>
      </div>
    </FloatingWindow>
  )
}

