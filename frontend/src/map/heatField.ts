/**
 * Turns the backend's coarse weather grid into a smooth image.
 *
 * `createHeatField` does the expensive part once per trip: for every pixel in the corridor
 * it finds the surrounding grid nodes and their bilinear weights. `paintHeatField` then only
 * does a few multiplications per pixel, which is cheap enough to run on every frame.
 */
import type { Condition, Heatmap } from '../lib/api'
import { RISK_LEVELS } from '../lib/risk'

export type HeatLayer = 'overall' | Condition

interface Size {
  width: number
  height: number
}

export interface HeatField {
  /** Corners as [lon, lat]: top-left, top-right, bottom-right, bottom-left. */
  corners: [[number, number], [number, number], [number, number], [number, number]]
  /** Per corridor pixel: image offset, opacity (0-1), and 4 node indexes with weights. */
  pixels: Uint32Array
  opacity: Float32Array
  nodes: Uint16Array
  weights: Float32Array
  hours: number
  scale: number
  layers: Record<HeatLayer, Uint8Array>
}

const LONGEST_SIDE = 560
const CORNERS = 4

export const mercatorY = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
const latitude = (y: number) => (Math.atan(Math.exp(y)) * 360) / Math.PI - 90

export function gridBounds({ grid }: Heatmap) {
  return {
    west: grid.lon0,
    east: grid.lon0 + (grid.cols - 1) * grid.lon_step,
    south: grid.lat0,
    north: grid.lat0 + (grid.rows - 1) * grid.lat_step,
  }
}

export function imageSize(heatmap: Heatmap): Size {
  const { west, east, south, north } = gridBounds(heatmap)
  const w = ((east - west) * Math.PI) / 180
  const h = mercatorY(north) - mercatorY(south)
  const scale = LONGEST_SIDE / Math.max(w, h)
  return { width: Math.max(2, Math.round(w * scale)), height: Math.max(2, Math.round(h * scale)) }
}

/** `mask` holds one opacity byte per pixel: 255 on the routes, fading to 0 at the corridor's edge. */
export function createHeatField(
  heatmap: Heatmap,
  { width, height }: Size,
  mask: Uint8Array,
): HeatField {
  const { grid } = heatmap
  const { west, east, south, north } = gridBounds(heatmap)
  const top = mercatorY(north)
  const bottom = mercatorY(south)

  const nodeAt = new Int32Array(grid.rows * grid.cols).fill(-1)
  heatmap.nodes.forEach(([row, col], i) => (nodeAt[row * grid.cols + col] = i))

  const size = mask.reduce((count, value) => count + (value ? 1 : 0), 0)
  const pixels = new Uint32Array(size)
  const opacity = new Float32Array(size)
  const nodes = new Uint16Array(size * CORNERS)
  const weights = new Float32Array(size * CORNERS)
  let n = 0

  for (let y = 0; y < height; y++) {
    // The map stretches the image in Mercator space, so rows are not evenly spaced in latitude.
    const lat = latitude(top + ((y + 0.5) / height) * (bottom - top))
    const gridRow = (lat - grid.lat0) / grid.lat_step
    const row = Math.min(Math.max(Math.floor(gridRow), 0), grid.rows - 2)
    const rowPart = gridRow - row
    for (let x = 0; x < width; x++) {
      const pixel = y * width + x
      if (!mask[pixel]) continue
      const gridCol = ((x + 0.5) / width) * (grid.cols - 1)
      const col = Math.min(Math.floor(gridCol), grid.cols - 2)
      const colPart = gridCol - col

      let total = 0
      for (let c = 0; c < CORNERS; c++) {
        const up = c >> 1
        const right = c & 1
        const node = nodeAt[(row + up) * grid.cols + col + right]
        const weight =
          node < 0 ? 0 : (up ? rowPart : 1 - rowPart) * (right ? colPart : 1 - colPart)
        nodes[n * CORNERS + c] = Math.max(node, 0)
        weights[n * CORNERS + c] = weight
        total += weight
      }
      if (total < 0.01) continue // no data here: the next pixel reuses this slot
      for (let c = 0; c < CORNERS; c++) weights[n * CORNERS + c] /= total
      pixels[n] = pixel
      opacity[n] = mask[pixel] / 255
      n++
    }
  }

  const wind = Uint8Array.from(heatmap.scores.wind)
  const rain = Uint8Array.from(heatmap.scores.rain)
  const snow = Uint8Array.from(heatmap.scores.snow)
  return {
    corners: [
      [west, north],
      [east, north],
      [east, south],
      [west, south],
    ],
    pixels: pixels.subarray(0, n),
    opacity: opacity.subarray(0, n),
    nodes: nodes.subarray(0, n * CORNERS),
    weights: weights.subarray(0, n * CORNERS),
    hours: heatmap.hours,
    scale: heatmap.score_scale,
    // As at checkpoints, the overall risk is the worst single condition.
    layers: { wind, rain, snow, overall: wind.map((w, i) => Math.max(w, rain[i], snow[i])) },
  }
}

const COLOR_STEPS = 250
const COLORS = colorTable()

/** RGBA for scores 0-5. Each level keeps its own colour, blending only near the borders. */
function colorTable(): Uint8ClampedArray {
  const rgb = RISK_LEVELS.map(({ color }) =>
    [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16)),
  )
  const table = new Uint8ClampedArray((COLOR_STEPS + 1) * 4)
  const blend = 0.18
  for (let i = 0; i <= COLOR_STEPS; i++) {
    const score = (i / COLOR_STEPS) * 5
    const border = Math.round(score)
    const mix = Math.min(Math.max((score - border) / (2 * blend) + 0.5, 0), 1)
    const below = rgb[Math.min(Math.max(border - 1, 0), 4)]
    const above = rgb[Math.min(border, 4)]
    for (let c = 0; c < 3; c++) table[i * 4 + c] = below[c] + (above[c] - below[c]) * mix
    // Calm weather stays faint, so that anything riskier stands out.
    table[i * 4 + 3] = 255 * Math.min(0.2 + 0.45 * Math.min(score, 1) + 0.05 * score, 0.8)
  }
  return table
}

/** Paints the corridor for a (fractional) hour into RGBA `image` data. */
export function paintHeatField(
  field: HeatField,
  layer: HeatLayer,
  hour: number,
  image: Uint8ClampedArray,
): void {
  const { pixels, opacity, nodes, weights } = field
  const values = field.layers[layer]
  const stride = field.hours + 1
  const before = Math.min(Math.floor(hour), field.hours - 1)
  const part = hour - before
  const toColor = COLOR_STEPS / (5 * field.scale)

  for (let i = 0, k = 0; i < pixels.length; i++) {
    let score = 0
    for (let c = 0; c < CORNERS; c++, k++) {
      const at = nodes[k] * stride + before
      score += weights[k] * (values[at] + (values[at + 1] - values[at]) * part)
    }
    const color = Math.round(score * toColor) * 4
    const out = pixels[i] * 4
    image[out] = COLORS[color]
    image[out + 1] = COLORS[color + 1]
    image[out + 2] = COLORS[color + 2]
    image[out + 3] = COLORS[color + 3] * opacity[i]
  }
}
