import { useEffect, useRef } from 'react'
import type { Heatmap, Trip } from '../lib/api'
import type { HeatLayer } from '../map/heatField'
import type { TripMapEvents } from '../map/TripMap'
import { TripMap } from '../map/TripMap'

interface Props extends TripMapEvents {
  trip: Trip | null
  heatmap: Heatmap | null
  selectedId: string | null
  checkpoint: number | null
  layer: HeatLayer | null
  hour: number
}

/** Mirrors React state onto the imperative `TripMap`. Effects run in order, top to bottom. */
export function MapView(props: Props) {
  const { trip, heatmap, selectedId, checkpoint, layer, hour } = props
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<TripMap | null>(null)
  const events = useRef<TripMapEvents>(props)
  useEffect(() => {
    events.current = props
  })

  useEffect(() => {
    const instance = new TripMap(container.current!, {
      onSelectRoute: (id) => events.current.onSelectRoute(id),
      onSelectCheckpoint: (index) => events.current.onSelectCheckpoint(index),
    })
    map.current = instance
    return () => instance.destroy()
  }, [])

  useEffect(() => void map.current?.setTrip(trip), [trip])
  useEffect(() => void map.current?.selectRoute(selectedId), [trip, selectedId])
  useEffect(() => void map.current?.setHeatmap(heatmap), [trip, heatmap])
  useEffect(() => {
    void map.current?.setTime(layer, hour)
  }, [trip, heatmap, selectedId, layer, hour])
  useEffect(() => {
    const route = trip?.routes.find((r) => r.id === selectedId)
    void map.current?.showCheckpoint(checkpoint === null ? null : (route?.checkpoints[checkpoint] ?? null))
  }, [trip, selectedId, checkpoint])

  return <div ref={container} className="map" role="region" aria-label="Route map" />
}
