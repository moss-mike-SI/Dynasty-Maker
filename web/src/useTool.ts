import { useEffect, useState } from 'react'
import { callTool } from './api.ts'

export type ToolState<T> =
  | { kind: 'loading' }
  | { kind: 'ok'; data: T }
  | { kind: 'error'; message: string }

export function useTool<T>(name: string, args: Record<string, unknown> = {}): ToolState<T> {
  const key = JSON.stringify(args)
  const [state, setState] = useState<ToolState<T>>({ kind: 'loading' })
  useEffect(() => {
    let cancelled = false
    callTool<T>(name, JSON.parse(key) as Record<string, unknown>)
      .then((data) => {
        if (!cancelled) setState({ kind: 'ok', data })
      })
      .catch((error: Error) => {
        if (!cancelled) setState({ kind: 'error', message: error.message })
      })
    return () => {
      cancelled = true
    }
  }, [name, key])
  return state
}
