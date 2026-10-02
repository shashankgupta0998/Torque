import { useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'

const DOUBLE_CLICK_WINDOW_MS = 500

/**
 * navigate() for CTA buttons: a repeat call to the same path within a short
 * window (a double-click) is ignored so only one history entry is pushed.
 */
export function useSingleNavigate() {
  const navigate = useNavigate()
  const last = useRef<{ to: string; at: number } | null>(null)

  return useCallback(
    (to: string) => {
      const now = Date.now()
      if (last.current && last.current.to === to && now - last.current.at < DOUBLE_CLICK_WINDOW_MS) return
      last.current = { to, at: now }
      navigate(to)
    },
    [navigate],
  )
}
