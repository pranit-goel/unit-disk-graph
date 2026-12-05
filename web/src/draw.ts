// Canvas 2D equivalents of the Tk canvas drawing in graph_editor.py.
import type { Point, View } from './graph'

export const GREEN = '#16a34a'
export const VERTEX_FILL = 'skyblue'

export type DiskStyle = { rgb: [number, number, number]; alpha: number; outline: string; factor: number }

/** Prepare a canvas for crisp drawing at devicePixelRatio. Returns ctx and CSS size. */
export function prepare(canvas: HTMLCanvasElement) {
  const dpr = window.devicePixelRatio || 1
  const { width, height } = canvas.getBoundingClientRect()
  const w = Math.max(1, Math.round(width * dpr))
  const h = Math.max(1, Math.round(height * dpr))
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w
    canvas.height = h
  }
  const ctx = canvas.getContext('2d')!
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, width, height)
  return { ctx, width, height }
}

export function line(ctx: CanvasRenderingContext2D, a: Point, b: Point, color: string, width: number) {
  ctx.beginPath()
  ctx.moveTo(a[0], a[1])
  ctx.lineTo(b[0], b[1])
  ctx.strokeStyle = color
  ctx.lineWidth = width
  ctx.lineCap = 'round'
  ctx.stroke()
}

export function vertex(
  ctx: CanvasRenderingContext2D,
  [x, y]: Point,
  label: string,
  fill = VERTEX_FILL,
  outline = 'black',
  outlineWidth = 2,
  radius = 16,
  font = 'bold 13px Arial, sans-serif',
) {
  ctx.beginPath()
  ctx.arc(x, y, radius, 0, Math.PI * 2)
  ctx.fillStyle = fill
  ctx.fill()
  ctx.lineWidth = outlineWidth
  ctx.strokeStyle = outline
  ctx.stroke()
  text(ctx, label, x, y, 'black', font, 'center', 'middle')
}

export function text(
  ctx: CanvasRenderingContext2D,
  s: string,
  x: number,
  y: number,
  color: string,
  font = '12px Arial, sans-serif',
  align: CanvasTextAlign = 'left',
  baseline: CanvasTextBaseline = 'middle',
) {
  ctx.font = font
  ctx.fillStyle = color
  ctx.textAlign = align
  ctx.textBaseline = baseline
  ctx.fillText(s, x, y)
}

/**
 * Translucent unit disks. Each disk is painted with opacity `alpha` over white,
 * so a pixel covered by k disks becomes white*(1-a)^k + c*(1-(1-a)^k) -- the
 * same shading disk_render.py computes for Tk (which has no alpha channel).
 */
export function unitDisks(ctx: CanvasRenderingContext2D, centers: Point[], unitPx: number, s: DiskStyle) {
  const r = unitPx * s.factor
  if (r < 1 || centers.length === 0) return
  const [cr, cg, cb] = s.rgb
  ctx.fillStyle = `rgba(${cr}, ${cg}, ${cb}, ${s.alpha})`
  for (const [x, y] of centers) {
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
  }
  ctx.strokeStyle = s.outline
  ctx.lineWidth = 1
  for (const [x, y] of centers) {
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.stroke()
  }
}

export function unitText(unit: number, view: View) {
  let s = `Unit distance: ${unit.toFixed(0)} px`
  if (Math.abs(view.zoom - 1) > 1e-9) s += `  (on screen: ${(unit * view.zoom).toFixed(0)} px)`
  return s
}

/** Green bar with end ticks, its length following the zoom. */
export function unitIndicator(ctx: CanvasRenderingContext2D, x: number, y: number, unit: number, view: View, labelDy: number) {
  const len = unit * view.zoom
  line(ctx, [x, y], [x + len, y], GREEN, 4)
  line(ctx, [x, y - 6], [x, y + 6], GREEN, 2)
  line(ctx, [x + len, y - 6], [x + len, y + 6], GREEN, 2)
  text(ctx, unitText(unit, view), x, y + labelDy, GREEN)
}

export function zoomLabel(ctx: CanvasRenderingContext2D, width: number, view: View) {
  text(ctx, `${(view.zoom * 100).toFixed(0)}%`, width - 8, 14, 'gray', '11px Arial, sans-serif', 'right')
}
