import type { FeatureCollection, Geometry } from 'geojson'
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  Popup,
  setWorkerUrl,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import type { ExpressionSpecification, GeoJSONSource, StyleSpecification } from 'maplibre-gl'
import type { Checkpoint, Heatmap, LonLat, Route, Trip } from '../lib/api'
import { routePath } from '../lib/api'
import { duration, routeLetter } from '../lib/format'
import { RISK_LEVELS } from '../lib/risk'
import { checkpointPopup } from './checkpointPopup'
import type { HeatLayer } from './heatField'
import { HeatmapOverlay } from './HeatmapOverlay'
import { labelPosition, truckPosition } from './routeGeometry'

// MapLibre looks for its worker next to its own file, which a bundled build moves.
setWorkerUrl(workerUrl)

const STYLE: StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: 'raster',
      tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
      tileSize: 256,
      maxzoom: 19,
      attribution:
        '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · Weather: <a href="https://open-meteo.com/">Open-Meteo</a>',
    },
  },
  layers: [
    { id: 'background', type: 'background', paint: { 'background-color': '#efefec' } },
    {
      id: 'osm',
      type: 'raster',
      source: 'osm',
      // Muted, so that the only strong colours on the map mean risk.
      paint: { 'raster-saturation': -0.85, 'raster-opacity': 0.75 },
    },
  ],
}

const RISK_COLOR: ExpressionSpecification = [
  'to-color',
  ['at', ['get', 'risk'], ['literal', RISK_LEVELS.map((level) => level.color)]],
]

const byZoom = (far: number, near: number): ExpressionSpecification => [
  'interpolate',
  ['linear'],
  ['zoom'],
  4,
  far,
  7,
  near,
]

const TRUCK_ICON =
  '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M1 6h13v10H1zM15 9h4l4 4v3h-8z"/><circle cx="6" cy="17.5" r="2.5" fill="currentColor" stroke="#ffc917" stroke-width="1.5"/><circle cx="18" cy="17.5" r="2.5" fill="currentColor" stroke="#ffc917" stroke-width="1.5"/></svg>'

const HIT_LAYERS = ['checkpoints-selected', 'checkpoints-other', 'route-hit']

export interface TripMapEvents {
  onSelectRoute: (id: string) => void
  /** `null` when the checkpoint's popup is closed. */
  onSelectCheckpoint: (index: number | null) => void
}

/** Owns the MapLibre map. React tells it what to show; it reports clicks back. */
export class TripMap {
  private readonly map: MapLibreMap
  private readonly events: TripMapEvents
  private readonly ready: Promise<void>
  private readonly truck: Marker
  private popup: Popup | null = null
  private labels = new Map<string, Marker>()
  private overlay: HeatmapOverlay | null = null
  private trip: Trip | null = null
  private selected: Route | null = null

  constructor(container: HTMLElement, events: TripMapEvents) {
    this.events = events
    this.map = new MapLibreMap({
      container,
      style: STYLE,
      center: [-97, 39],
      zoom: 3.6,
      maxPitch: 0,
      dragRotate: false,
      attributionControl: false,
    })
    this.map.touchZoomRotate.disableRotation()
    this.map.addControl(new AttributionControl({ compact: false }), 'bottom-right')
    this.map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    const truck = document.createElement('div')
    truck.className = 'truck'
    truck.innerHTML = TRUCK_ICON
    truck.title = 'Truck position at the selected hour'
    this.truck = new Marker({ element: truck })
    // "style.load" rather than "load": the routes shouldn't wait for slow map tiles.
    this.ready = new Promise((resolve) => {
      this.map.once('style.load', () => {
        this.addLayers()
        this.addInteractions()
        resolve()
      })
    })
  }

  destroy() {
    this.map.remove()
  }

  async setTrip(trip: Trip | null) {
    await this.ready
    this.trip = trip
    this.selected = null
    this.closePopup()
    this.truck.remove()
    this.labels.forEach((marker) => marker.remove())
    this.labels.clear()
    this.map.getSource<GeoJSONSource>('stretches')!.setData(stretches(trip))
    this.map.getSource<GeoJSONSource>('checkpoints')!.setData(checkpointPoints(trip))
    if (!trip) return

    const bounds = new LngLatBounds()
    for (const route of trip.routes) {
      routePath(route).forEach((point) => bounds.extend(point))
      this.labels.set(route.id, this.addLabel(route, trip.routes))
    }
    this.map.resize() // the results panel has just taken part of the map's width
    const small = this.map.getContainer().clientWidth < 600
    this.map.fitBounds(bounds, {
      padding: small ? 40 : { top: 80, bottom: 60, left: 70, right: 70 },
      duration: 900,
    })
  }

  async selectRoute(id: string | null) {
    await this.ready
    this.selected = this.trip?.routes.find((route) => route.id === id) ?? null
    if (!this.selected) return
    for (const layer of ['route-other-casing', 'route-other', 'checkpoints-other']) {
      this.map.setFilter(layer, ['!=', ['get', 'route'], id])
    }
    for (const layer of ['route-selected-casing', 'route-selected', 'checkpoints-selected']) {
      this.map.setFilter(layer, ['==', ['get', 'route'], id])
    }
    this.labels.forEach((marker, route) => {
      marker.getElement().classList.toggle('is-selected', route === id)
      marker.getElement().setAttribute('aria-pressed', String(route === id))
    })
    this.truck.setLngLat(truckPosition(this.selected, 0)).addTo(this.map)
  }

  async setHeatmap(heatmap: Heatmap | null) {
    await this.ready
    this.overlay?.remove()
    this.overlay =
      heatmap && this.trip
        ? new HeatmapOverlay(this.map, heatmap, this.trip.routes.map(routePath), 'route-other-casing')
        : null
  }

  async setTime(layer: HeatLayer | null, hour: number) {
    await this.ready
    this.overlay?.show(layer, hour)
    if (this.selected) this.truck.setLngLat(truckPosition(this.selected, hour * 3600))
  }

  async showCheckpoint(checkpoint: Checkpoint | null) {
    await this.ready
    this.closePopup()
    if (!checkpoint) return
    const position: LonLat = [checkpoint.lon, checkpoint.lat]
    const popup = new Popup({ maxWidth: '260px', offset: 10, closeOnClick: false })
      .setLngLat(position)
      .setDOMContent(checkpointPopup(checkpoint))
      .addTo(this.map)
    this.popup = popup
    popup.on('close', () => {
      // Ignore closes made by this class; only the user's should clear the selection.
      if (this.popup === popup) this.events.onSelectCheckpoint(null)
    })
    if (!this.map.getBounds().contains(position)) this.map.easeTo({ center: position })
  }

  private closePopup() {
    const popup = this.popup
    this.popup = null
    popup?.remove()
  }

  private addLabel(route: Route, all: Route[]): Marker {
    const element = document.createElement('button')
    element.type = 'button'
    element.className = 'route-label'
    element.textContent = `${routeLetter(route.rank)}: ${duration(route.duration_seconds)}`
    element.addEventListener('click', (event) => {
      event.stopPropagation()
      this.events.onSelectRoute(route.id)
    })
    const others = all.filter((other) => other !== route)
    return new Marker({ element, anchor: 'bottom', offset: [0, -8] })
      .setLngLat(labelPosition(route, others))
      .addTo(this.map)
  }

  private addLayers() {
    const { map } = this
    map.addSource('stretches', { type: 'geojson', data: stretches(null) })
    map.addSource('checkpoints', { type: 'geojson', data: checkpointPoints(null) })
    const line = (id: string, color: string | ExpressionSpecification, width: number, opacity = 1) =>
      map.addLayer({
        id,
        type: 'line',
        source: 'stretches',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': color, 'line-width': width, 'line-opacity': opacity },
      })
    const circle = (id: string, radius: number, stroke: number) =>
      map.addLayer({
        id,
        type: 'circle',
        source: 'checkpoints',
        paint: {
          'circle-color': RISK_COLOR,
          'circle-stroke-color': '#fff',
          // Smaller when zoomed out, so 10-mile checkpoints don't merge into a band.
          'circle-stroke-width': byZoom(stroke * 0.25, stroke),
          'circle-radius': byZoom(radius * 0.35, radius),
        },
      })
    line('route-other-casing', '#ffffff', 6)
    line('route-other', RISK_COLOR, 3)
    circle('checkpoints-other', 4, 1)
    line('route-selected-casing', '#15171a', 10)
    line('route-selected', RISK_COLOR, 6)
    circle('checkpoints-selected', 7, 2)
    line('route-hit', '#000000', 20, 0)
  }

  private addInteractions() {
    const { map } = this
    const hit = (x: number, y: number) => {
      const features = map.queryRenderedFeatures(
        [
          [x - 4, y - 4],
          [x + 4, y + 4],
        ],
        { layers: HIT_LAYERS },
      )
      return features.find((feature) => feature.layer.id !== 'route-hit') ?? features[0]
    }
    map.on('click', ({ point }) => {
      const feature = hit(point.x, point.y)
      if (!feature) {
        this.events.onSelectCheckpoint(null)
        return
      }
      this.events.onSelectRoute(feature.properties.route)
      if (feature.layer.id !== 'route-hit') {
        this.events.onSelectCheckpoint(feature.properties.index)
      }
    })
    map.on('mousemove', ({ point }) => {
      map.getCanvas().style.cursor = hit(point.x, point.y) ? 'pointer' : ''
    })
  }
}

function collection<G extends Geometry>(
  trip: Trip | null,
  geometry: (checkpoint: Checkpoint) => G,
): FeatureCollection<G> {
  return {
    type: 'FeatureCollection',
    features: (trip?.routes ?? []).flatMap((route) =>
      route.checkpoints.map((checkpoint, index) => ({
        type: 'Feature' as const,
        properties: { route: route.id, risk: checkpoint.risk, index },
        geometry: geometry(checkpoint),
      })),
    ),
  }
}

const stretches = (trip: Trip | null) =>
  collection(trip, ({ covers }) => ({ type: 'LineString', coordinates: covers.path }))

const checkpointPoints = (trip: Trip | null) =>
  collection(trip, ({ lon, lat }) => ({ type: 'Point', coordinates: [lon, lat] }))
