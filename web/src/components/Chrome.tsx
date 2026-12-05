import type { Mode } from '../editor'
import { formatAdjacency, formatEdges, formatVertices, type Graph } from '../graph'

type Action = { label: string; onClick: () => void; disabled?: boolean; mode?: Mode }

export function Toolbar({ groups, mode }: { groups: Action[][]; mode: Mode }) {
  return (
    <nav className="toolbar" aria-label="Editor tools">
      {groups.map((group, gi) => (
        <div className="group" key={gi} role="group">
          {group.map((a) => (
            <button
              key={a.label}
              type="button"
              onClick={a.onClick}
              disabled={a.disabled}
              aria-pressed={a.mode ? a.mode === mode : undefined}
              className={a.mode && a.mode === mode ? 'active' : undefined}
            >
              {a.label}
            </button>
          ))}
        </div>
      ))}
    </nav>
  )
}

export function UnitSlider({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return (
    <div className="unit-row">
      <label htmlFor="unit">Unit distance:</label>
      <output htmlFor="unit">{`${value.toFixed(0)} px`}</output>
      <input id="unit" type="range" min={0} max={500} step={1} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  )
}

export function InfoBar({ G }: { G: Graph }) {
  const boxes: [string, string][] = [
    ['Vertex set', formatVertices(G)],
    ['Edge set', formatEdges(G)],
    ['Adjacency list', formatAdjacency(G)],
  ]
  return (
    <section className="info" aria-label="Graph structure">
      {boxes.map(([title, body]) => (
        <fieldset key={title}>
          <legend>{title}</legend>
          <pre>{body}</pre>
        </fieldset>
      ))}
    </section>
  )
}
