import { useEffect, useRef } from 'react'
import type { EditorConfig } from '../api'
import type { EditorState } from '../editor'
import type { Point } from '../graph'
import { GREEN, line, prepare, unitDisks, unitIndicator, vertex, zoomLabel } from '../draw'
import { usePanZoom, useResize } from '../usePanZoom'

type Props = { ed: EditorState; config: EditorConfig; version: number; rerender: () => void }

/** Left panel: the original graph (draw_original_graph + on_press/on_drag/on_release). */
export function OriginalPanel({ ed, version, rerender }: Props) {
  const ref = useRef<HTMLCanvasElement>(null)

  const draw = () => {
    const canvas = ref.current
    if (!canvas) return
    const { ctx, width } = prepare(canvas)
    const view = ed.viewMain
    for (const [u, v] of ed.G.edges()) {
      const a = view.toScreen(...ed.positions.get(u)!)
      const b = view.toScreen(...ed.positions.get(v)!)
      if (ed.highlight.has(u) && ed.highlight.has(v)) line(ctx, a, b, '#dc2626', 5)
      else line(ctx, a, b, 'black', 2)
    }
    for (const [node, world] of ed.positions) {
      const p = view.toScreen(...world)
      if (node === ed.selected) vertex(ctx, p, String(node), 'orange')
      else if (ed.highlight.has(node)) vertex(ctx, p, String(node), '#f87171', '#991b1b', 3)
      else if (ed.selVertices.has(node)) vertex(ctx, p, String(node), '#fde047')
      else vertex(ctx, p, String(node))
    }
    zoomLabel(ctx, width, view)
  }

  useEffect(draw)
  useResize(ref, (w, h) => {
    ed.mainSize = [w, h]
    draw()
  })
  const { startPan, isPanning } = usePanZoom(ref, () => ed.viewMain, rerender, false)

  const local = (e: React.PointerEvent): Point => {
    const r = ref.current!.getBoundingClientRect()
    return [e.clientX - r.left, e.clientY - r.top]
  }

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return
    const [x, y] = local(e)
    const node = ed.findNode(x, y)
    ed.dragging = null
    ed.moved = false
    ed.dragStart = [x, y]
    ref.current!.setPointerCapture(e.pointerId)

    switch (ed.mode) {
      case 'Move':
        if (node !== null) ed.dragging = node
        else startPan(x, y) // dragging empty space pans the shared view
        break
      case 'Add vertex':
        if (node === null) ed.addNode(...ed.viewMain.toWorld(x, y))
        break
      case 'Add edge':
        if (node !== null) ed.handleEdgeSelection(node)
        break
      case 'Delete vertex':
        if (node !== null) ed.deleteNode(node)
        break
      case 'Delete edge':
        if (node !== null) ed.handleEdgeDeletion(node)
        break
      case 'Select':
        if (node !== null) {
          if (ed.selVertices.has(node)) ed.selVertices.delete(node)
          else ed.selVertices.add(node)
        }
        break
    }
    rerender()
  }

  const onPointerMove = (e: React.PointerEvent) => {
    if (ed.mode !== 'Move' || isPanning() || ed.dragging === null || !ed.dragStart) return
    const [x, y] = local(e)
    if (Math.hypot(x - ed.dragStart[0], y - ed.dragStart[1]) > 3) ed.moved = true
    if (ed.moved) {
      // coordinates change, graph structure does not
      ed.positions.set(ed.dragging, ed.viewMain.toWorld(x, y))
      rerender()
    }
  }

  const onPointerUp = () => {
    ed.dragging = null
    ed.dragStart = null
  }

  return (
    <canvas
      ref={ref}
      className="graph-canvas"
      data-version={version}
      aria-label="Original graph editor canvas"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
    />
  )
}

/**
 * Right panel: the graph determined by the unit-distance condition
 * (draw_distance_graph). Uses the same view as the left panel.
 */
export function DistancePanel({ ed, config, version, rerender }: Props) {
  const ref = useRef<HTMLCanvasElement>(null)

  const draw = () => {
    const canvas = ref.current
    if (!canvas) return
    const { ctx, width } = prepare(canvas)
    const view = ed.viewMain
    const screen = new Map<number, Point>()
    for (const [v, p] of ed.positions) screen.set(v, view.toScreen(...p))

    if (ed.positions.size)
      unitDisks(ctx, [...screen.values()], ed.unitLength * view.zoom, {
        rgb: config.DISK_RGB,
        alpha: config.DISK_ALPHA,
        outline: config.DISK_OUTLINE,
        factor: config.DISK_RADIUS_FACTOR,
      })

    unitIndicator(ctx, 30, 35, ed.unitLength, view, 18)

    // edge rule from draw_distance_graph: distance <= unit length, in world units
    const nodes = ed.G.nodes()
    for (let i = 0; i < nodes.length; i++) {
      for (const v of nodes.slice(i + 1)) {
        const [x1, y1] = ed.positions.get(nodes[i])!
        const [x2, y2] = ed.positions.get(v)!
        if (Math.hypot(x2 - x1, y2 - y1) <= ed.unitLength) line(ctx, screen.get(nodes[i])!, screen.get(v)!, GREEN, 2)
      }
    }
    for (const [node, p] of screen) vertex(ctx, p, String(node))
    zoomLabel(ctx, width, view)
  }

  useEffect(draw)
  useResize(ref, draw)
  usePanZoom(ref, () => ed.viewMain, rerender, true)

  return <canvas ref={ref} className="graph-canvas pan" data-version={version} aria-label="Unit distance graph canvas" />
}
