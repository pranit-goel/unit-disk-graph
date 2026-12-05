import { useEffect, useRef, type RefObject } from 'react'
import { WHEEL_STEP, type View } from './graph'

/**
 * bind_view_events: wheel zooms around the pointer, Shift+wheel pans sideways,
 * middle/right drag pans (and left drag too when leftDragPans).
 * Returns startPan so a canvas can also pan from its own left-button handler.
 */
export function usePanZoom(
  canvasRef: RefObject<HTMLCanvasElement | null>,
  getView: () => View,
  onChange: () => void,
  leftDragPans: boolean,
  beforeUse?: () => void,
) {
  const pan = useRef<[number, number] | null>(null)
  const cb = useRef({ getView, onChange, beforeUse })
  cb.current = { getView, onChange, beforeUse }

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const local = (e: MouseEvent): [number, number] => {
      const r = canvas.getBoundingClientRect()
      return [e.clientX - r.left, e.clientY - r.top]
    }
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      cb.current.beforeUse?.()
      const step = (e.deltaY || e.deltaX) < 0 ? 1 : -1
      const view = cb.current.getView()
      if (e.shiftKey) view.panBy(40 * step, 0)
      else view.zoomAt(...local(e), WHEEL_STEP ** step)
      cb.current.onChange()
    }
    const onDown = (e: PointerEvent) => {
      if (e.button === 1 || e.button === 2 || (e.button === 0 && leftDragPans)) {
        e.preventDefault()
        cb.current.beforeUse?.()
        canvas.setPointerCapture(e.pointerId)
        pan.current = local(e)
      }
    }
    const onMove = (e: PointerEvent) => {
      if (!pan.current) return
      const [x, y] = local(e)
      cb.current.getView().panBy(x - pan.current[0], y - pan.current[1])
      pan.current = [x, y]
      cb.current.onChange()
    }
    const onUp = () => {
      pan.current = null
    }
    const noMenu = (e: Event) => e.preventDefault()
    canvas.addEventListener('wheel', onWheel, { passive: false })
    canvas.addEventListener('pointerdown', onDown)
    canvas.addEventListener('pointermove', onMove)
    canvas.addEventListener('pointerup', onUp)
    canvas.addEventListener('pointercancel', onUp)
    canvas.addEventListener('contextmenu', noMenu)
    return () => {
      canvas.removeEventListener('wheel', onWheel)
      canvas.removeEventListener('pointerdown', onDown)
      canvas.removeEventListener('pointermove', onMove)
      canvas.removeEventListener('pointerup', onUp)
      canvas.removeEventListener('pointercancel', onUp)
      canvas.removeEventListener('contextmenu', noMenu)
    }
  }, [canvasRef, leftDragPans])

  return {
    startPan: (x: number, y: number) => {
      pan.current = [x, y]
    },
    isPanning: () => pan.current !== null,
  }
}

/** Redraw when the element is resized. */
export function useResize(ref: RefObject<HTMLElement | null>, onResize: (w: number, h: number) => void) {
  const cb = useRef(onResize)
  cb.current = onResize
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => cb.current(entry.contentRect.width, entry.contentRect.height))
    ro.observe(el)
    return () => ro.disconnect()
  }, [ref])
}
