import { useRef, useState, type ReactNode } from 'react'

type Props = { title: string; width: number; height: number; onClose: () => void; children: ReactNode }

/** A draggable, non-modal window standing in for a Tk Toplevel. */
export function FloatingWindow({ title, width, height, onClose, children }: Props) {
  const [pos, setPos] = useState(() => ({
    x: Math.max(0, (window.innerWidth - width) / 2),
    y: Math.max(0, (window.innerHeight - height) / 2),
  }))
  const drag = useRef<{ dx: number; dy: number } | null>(null)

  return (
    <section
      className="window"
      role="dialog"
      aria-label={title}
      style={{ left: pos.x, top: pos.y, width: Math.min(width, window.innerWidth), height: Math.min(height, window.innerHeight) }}
    >
      <header
        className="window-title"
        onPointerDown={(e) => {
          if ((e.target as HTMLElement).closest('button')) return
          drag.current = { dx: e.clientX - pos.x, dy: e.clientY - pos.y }
          e.currentTarget.setPointerCapture(e.pointerId)
        }}
        onPointerMove={(e) => {
          if (drag.current)
            setPos({ x: Math.max(0, e.clientX - drag.current.dx), y: Math.max(0, e.clientY - drag.current.dy) })
        }}
        onPointerUp={() => (drag.current = null)}
      >
        <h2>{title}</h2>
        <button type="button" className="close" onClick={onClose} aria-label={`Close ${title}`}>
          {'\u00d7'}
        </button>
      </header>
      <div className="window-body">{children}</div>
    </section>
  )
}
