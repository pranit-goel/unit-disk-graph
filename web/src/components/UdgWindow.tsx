import { useEffect, useRef, useState } from 'react'
import { api, type EditorConfig } from '../api'
import type { EditorState } from '../editor'
import type { Point } from '../graph'
import { GREEN, line, prepare, text, unitDisks, unitIndicator, vertex, zoomLabel } from '../draw'
import { usePanZoom, useResize } from '../usePanZoom'
import { FloatingWindow } from './FloatingWindow'

type Props = { ed: EditorState; config: EditorConfig; version: number; rerender: () => void; onClose: () => void }

/** The "UDG realization" pop-up window (open_udg_window / draw_udg_graph). */
export function UdgWindow({ ed, config, version, rerender, onClose }: Props) {
  const ref = useRef<HTMLCanvasElement>(null)
  const [world, setWorld] = useState<Map<number, Point> | null>(null)
  const [error, setError] = useState<string | null>(null)
  const layout = ed.udgLayout
  const unit = ed.unitLength

  // udg_bridge.place_centered(layout, unit_px) is computed by Python
  useEffect(() => {
    if (!layout || unit < 1) {
      setWorld(null)
      return
    }
    let stale = false
    const pts = [...layout].map(([id, [x, y]]) => ({ id, x, y }))
    api
      .placeCentered(pts, unit)
      .then((r) => {
        if (stale) return
        setError(null)
        setWorld(new Map(r.positions.map((p) => [p.id, [p.x, p.y] as Point])))
      })
      .catch((e: Error) => !stale && setError(e.message))
    return () => {
      stale = true
    }
  }, [layout, unit])

  const ensureView = () => {
    const canvas = ref.current
    if (ed.udgViewReady || !canvas) return
    const { width, height } = canvas.getBoundingClientRect()
    if (width < 100 || height < 100) return
    ed.viewUdg.centerWorldOrigin(width, height, 60)
    ed.udgViewReady = true
  }

  const draw = () => {
    const canvas = ref.current
    if (!canvas) return
    ensureView()
    const { ctx, width, height } = prepare(canvas)
    const view = ed.viewUdg
    const ready = layout && unit >= 1 && world && world.size === layout.size
    const screen = new Map<number, Point>()
    if (ready) {
      for (const [v, p] of world) screen.set(v, view.toScreen(...p))
      unitDisks(ctx, [...screen.values()], unit * view.zoom, {
        rgb: config.DISK_RGB,
        alpha: config.DISK_ALPHA,
        outline: config.DISK_OUTLINE,
        factor: config.DISK_RADIUS_FACTOR,
      })
    }
    text(ctx, 'UDG realization', 12, 14, GREEN, 'bold 13px Arial, sans-serif')
    zoomLabel(ctx, width, view)

    const note = (lines: string[]) => lines.forEach((s, i) => text(ctx, s, 12, 46 + i * 16, 'gray', '12px Arial, sans-serif'))
    if (error) return note(['Python API error:', error])
    if (!layout) return note(["Press 'Make UDG' to compute", 'a unit disk realization.'])
    if (unit < 1) return note(['The unit distance is 0:', 'raise the slider to see', 'the realization.'])
    if (!ready) return

    unitIndicator(ctx, 30, 40, unit, view, 16)

    // vertices that share a point are drawn as one orange circle
    const groups = new Map<string, number[]>()
    for (const node of [...world.keys()].sort((a, b) => a - b)) {
      const [x, y] = world.get(node)!
      const key = `${Math.round(x * 1e6) / 1e6},${Math.round(y * 1e6) / 1e6}`
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key)!.push(node)
    }
    const list = [...groups.values()]

    // edges = every pair of points within one unit, tested in world units
    for (let i = 0; i < list.length; i++) {
      for (const b of list.slice(i + 1)) {
        const [x1, y1] = world.get(list[i][0])!
        const [x2, y2] = world.get(b[0])!
        if (Math.hypot(x2 - x1, y2 - y1) <= unit) line(ctx, screen.get(list[i][0])!, screen.get(b[0])!, GREEN, 2)
      }
    }
    for (const members of list) {
      const p = screen.get(members[0])!
      if (members.length === 1) vertex(ctx, p, String(members[0]))
      else {
        vertex(ctx, p, members.join(','), '#fdba74', '#c2410c', 3, 20, 'bold 10px Arial, sans-serif')
        text(ctx, `x${members.length}`, p[0] + 20, p[1] - 20, '#c2410c', 'bold 11px Arial, sans-serif', 'left', 'bottom')
      }
    }
    const stacked = list.filter((m) => m.length > 1)
    if (stacked.length)
      text(
        ctx,
        'Vertices at the same point (orange): ' + stacked.map((g) => `{${g.join(',')}}`).join('   '),
        12,
        height - 10,
        '#c2410c',
        '12px Arial, sans-serif',
        'left',
        'bottom',
      )
  }

  useEffect(draw)
  useResize(ref, draw)
  usePanZoom(ref, () => ed.viewUdg, rerender, true, ensureView)

  return (
    <FloatingWindow title="UDG realization" width={620} height={680} onClose={onClose}>
      <canvas ref={ref} className="graph-canvas pan udg-canvas" data-version={version} aria-label="UDG realization canvas" />
    </FloatingWindow>
  )
}
