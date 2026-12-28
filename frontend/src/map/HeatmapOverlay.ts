import type { CanvasSource, Map as MapLibreMap } from 'maplibre-gl'
import type { Heatmap, LonLat } from '../lib/api'
import type { HeatField, HeatLayer } from './heatField'
import { createHeatField, gridBounds, imageSize, mercatorY, paintHeatField } from './heatField'

const ID = 'heatmap'
const FADE_STEPS = 12

/** Draws the weather corridor into a canvas that the map shows beneath the routes. */
export class HeatmapOverlay {
  private readonly map: MapLibreMap
  private readonly field: HeatField
  private readonly context: CanvasRenderingContext2D
  private readonly image: ImageData
  private layer: HeatLayer | null | undefined
  private hour = 0

  constructor(map: MapLibreMap, heatmap: Heatmap, paths: LonLat[][], beforeLayer: string) {
    this.map = map
    const size = imageSize(heatmap)
    this.field = createHeatField(heatmap, size, corridorMask(heatmap, paths, size))
    const canvas = document.createElement('canvas')
    canvas.width = size.width
    canvas.height = size.height
    this.context = canvas.getContext('2d')!
    this.image = this.context.createImageData(size.width, size.height)

    map.addSource(ID, { type: 'canvas', canvas, coordinates: this.field.corners, animate: false })
    map.addLayer(
      { id: ID, type: 'raster', source: ID, paint: { 'raster-fade-duration': 0 } },
      beforeLayer,
    )
    map.on('moveend', this.upload)
  }

  show(layer: HeatLayer | null, hour: number) {
    if (layer === this.layer && hour === this.hour) return
    if (layer !== this.layer) {
      this.map.setLayoutProperty(ID, 'visibility', layer ? 'visible' : 'none')
    }
    this.layer = layer
    this.hour = hour
    if (!layer) return
    paintHeatField(this.field, layer, hour, this.image.data)
    this.context.putImageData(this.image, 0, 0)
    this.upload()
  }

  remove() {
    this.map.off('moveend', this.upload)
    this.map.removeLayer(ID)
    this.map.removeSource(ID)
  }

  /** Copies the canvas to the GPU once. A permanently playing source would redraw non-stop. */
  private upload = () => {
    const source = this.map.getSource<CanvasSource>(ID)
    source?.play()
    source?.pause()
  }
}

/** Opacity of the corridor: solid around the routes, fading out towards its edge. */
function corridorMask(
  heatmap: Heatmap,
  paths: LonLat[][],
  { width, height }: { width: number; height: number },
): Uint8Array {
  const { west, east, south, north } = gridBounds(heatmap)
  const top = mercatorY(north)
  const bottom = mercatorY(south)
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext('2d', { willReadFrequently: true })!
  context.lineCap = context.lineJoin = 'round'

  const line = new Path2D()
  for (const path of paths) {
    path.forEach(([lon, lat], i) => {
      const x = ((lon - west) / (east - west)) * width
      const y = ((mercatorY(lat) - top) / (bottom - top)) * height
      if (i) line.lineTo(x, y)
      else line.moveTo(x, y)
    })
  }

  // Each stroke is narrower and more opaque, and replaces the one below it. (A canvas blur
  // filter would be shorter, but Safari does not support it.)
  const milesWide = (east - west) * 69 * Math.cos((((north + south) / 2) * Math.PI) / 180)
  const corridor = 2 * heatmap.half_width_miles * (width / milesWide)
  for (let step = 1; step <= FADE_STEPS; step++) {
    const share = step / FADE_STEPS
    context.lineWidth = corridor * (1 - 0.6 * (share - 1 / FADE_STEPS))
    context.globalCompositeOperation = 'destination-out'
    context.strokeStyle = '#000'
    context.stroke(line)
    context.globalCompositeOperation = 'source-over'
    context.strokeStyle = `rgba(0, 0, 0, ${share})`
    context.stroke(line)
  }

  const { data } = context.getImageData(0, 0, width, height)
  return Uint8Array.from({ length: width * height }, (_, i) => data[i * 4 + 3])
}
