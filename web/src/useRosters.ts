import { useEffect, useState } from 'react'
import { getRosters, type Rosters } from './api.ts'
import type { ToolState } from './useTool.ts'

export function useRosters(): ToolState<Rosters> {
  const [state, setState] = useState<ToolState<Rosters>>({ kind: 'loading' })
  useEffect(() => {
    let cancelled = false
    getRosters()
      .then((data) => {
        if (!cancelled) setState({ kind: 'ok', data })
      })
      .catch((error: Error) => {
        if (!cancelled) setState({ kind: 'error', message: error.message })
      })
    return () => {
      cancelled = true
    }
  }, [])
  return state
}
