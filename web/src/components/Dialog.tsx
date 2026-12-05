import { useEffect, useRef, useState } from 'react'

/** Replaces tkinter simpledialog / messagebox. */
export type DialogRequest =
  | { kind: 'message'; title: string; text: string; tone?: 'info' | 'warning' | 'error'; resolve: () => void }
  | { kind: 'confirm'; title: string; text: string; resolve: (ok: boolean) => void }
  | { kind: 'string'; title: string; text: string; initial?: string; resolve: (v: string | null) => void }
  | { kind: 'integer'; title: string; text: string; min: number; max: number; resolve: (v: number | null) => void }

export function Dialog({ req, onDone }: { req: DialogRequest; onDone: () => void }) {
  const [value, setValue] = useState(req.kind === 'string' ? (req.initial ?? '') : '')
  const [error, setError] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const okRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (input.current) {
      input.current.focus()
      input.current.select()
    } else okRef.current?.focus()
  }, [])

  const cancel = () => {
    if (req.kind === 'message') req.resolve()
    else if (req.kind === 'confirm') req.resolve(false)
    else req.resolve(null)
    onDone()
  }

  const ok = () => {
    if (req.kind === 'integer') {
      const n = Number(value)
      if (!Number.isInteger(n) || value.trim() === '') return setError('Not an integer.')
      if (n < req.min || n > req.max) return setError(`Enter a value between ${req.min} and ${req.max}.`)
      req.resolve(n)
    } else if (req.kind === 'string') req.resolve(value)
    else if (req.kind === 'confirm') req.resolve(true)
    else req.resolve()
    onDone()
  }

  const hasInput = req.kind === 'string' || req.kind === 'integer'
  return (
    <div className="backdrop" onKeyDown={(e) => e.key === 'Escape' && cancel()}>
      <form
        className="dialog"
        role="alertdialog"
        aria-labelledby="dialog-title"
        onSubmit={(e) => {
          e.preventDefault()
          ok()
        }}
      >
        <h2 id="dialog-title" className={req.kind === 'message' ? `tone-${req.tone ?? 'info'}` : undefined}>
          {req.title}
        </h2>
        {hasInput ? (
          <label className="dialog-text">
            {req.text}
            <input
              ref={input}
              value={value}
              inputMode={req.kind === 'integer' ? 'numeric' : undefined}
              onChange={(e) => {
                setValue(e.target.value)
                setError('')
              }}
            />
          </label>
        ) : (
          <p className="dialog-text">{req.text}</p>
        )}
        {error && (
          <p className="dialog-error" role="alert">
            {error}
          </p>
        )}
        <div className="dialog-buttons">
          {req.kind !== 'message' && (
            <button type="button" onClick={cancel}>
              {req.kind === 'confirm' ? 'No' : 'Cancel'}
            </button>
          )}
          <button ref={okRef} type="submit" className="primary">
            {req.kind === 'confirm' ? 'Yes' : 'OK'}
          </button>
        </div>
      </form>
    </div>
  )
}
