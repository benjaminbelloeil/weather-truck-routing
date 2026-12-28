import { useCallback, useEffect, useRef, useState } from 'react'
import type { Heatmap, Trip, TripRequest } from './lib/api'
import { fetchHeatmap, planTrip } from './lib/api'

/** Loads a trip, then its heatmap. The routes are shown without waiting for the latter. */
export function useTrip() {
  const [trip, setTrip] = useState<Trip | null>(null)
  const [timezone, setTimezone] = useState('UTC')
  const [planning, setPlanning] = useState(false)
  const [error, setError] = useState('')
  const [heatmap, setHeatmap] = useState<Heatmap | null>(null)
  const [heatmapLoading, setHeatmapLoading] = useState(false)
  const [heatmapError, setHeatmapError] = useState('')
  const current = useRef<AbortController | null>(null)

  const loadHeatmap = useCallback(async (forTrip: Trip) => {
    const { signal } = current.current!
    setHeatmapLoading(true)
    setHeatmapError('')
    try {
      setHeatmap(await fetchHeatmap(forTrip, signal))
    } catch (cause) {
      if (signal.aborted) return
      setHeatmapError((cause as Error).message)
    }
    setHeatmapLoading(false)
  }, [])

  const plan = useCallback(
    async (request: TripRequest): Promise<Trip | null> => {
      current.current?.abort() // a newer search replaces one in progress
      const { signal } = (current.current = new AbortController())
      setPlanning(true)
      setError('')
      setTrip(null)
      setHeatmap(null)
      setHeatmapLoading(false)
      setHeatmapError('')
      try {
        const planned = await planTrip(request, signal)
        setTimezone(request.origin.timezone)
        setTrip(planned)
        setPlanning(false)
        void loadHeatmap(planned)
        return planned
      } catch (cause) {
        if (signal.aborted) return null
        setError((cause as Error).message)
        setPlanning(false)
        return null
      }
    },
    [loadHeatmap],
  )

  useEffect(() => () => current.current?.abort(), [])

  return {
    trip,
    timezone,
    planning,
    error,
    heatmap,
    heatmapLoading,
    heatmapError,
    plan,
    retryHeatmap: () => trip && void loadHeatmap(trip),
  }
}
