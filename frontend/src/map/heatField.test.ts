import { describe, expect, it } from 'vitest'
import type { Heatmap } from '../lib/api'
import { RISK_LEVELS } from '../lib/risk'
import { createHeatField, imageSize, paintHeatField } from './heatField'

/** A 2x2 grid over two hours. Scores: `west` at the two western nodes, `east` at the others. */
function heatmap(west: [number, number], east: [number, number]): Heatmap {
  const scores = [...west, ...east, ...west, ...east]
  return {
    hours: 1,
    score_scale: 50,
    half_width_miles: 10,
    grid: { lat0: 40, lon0: -100, lat_step: 1, lon_step: 1, rows: 2, cols: 2 },
    nodes: [
      [0, 0],
      [0, 1],
      [1, 0],
      [1, 1],
    ],
    scores: { wind: scores, rain: scores.map(() => 0), snow: scores.map(() => 0) },
  }
}

function paint(data: Heatmap, hour: number, layer: 'overall' | 'rain' = 'overall') {
  const size = imageSize(data)
  const field = createHeatField(data, size, new Uint8Array(size.width * size.height).fill(255))
  const image = new Uint8ClampedArray(size.width * size.height * 4)
  paintHeatField(field, layer, hour, image)
  return (x: number) => {
    const at = (Math.floor(size.height / 2) * size.width + Math.floor(x * (size.width - 1))) * 4
    return '#' + [...image.slice(at, at + 3)].map((v) => v.toString(16).padStart(2, '0')).join('')
  }
}

const [low, moderate, high, severe] = RISK_LEVELS.map((level) => level.color)

describe('heat field', () => {
  it('colours each risk level like the rest of the UI', () => {
    const at = paint(heatmap([25, 25], [175, 175]), 0) // 0.5 = Low, 3.5 = Severe
    expect(at(0)).toBe(low)
    expect(at(1)).toBe(severe)
  })

  it('interpolates between places', () => {
    expect(paint(heatmap([25, 25], [125, 125]), 0)(0.5)).toBe(moderate)
  })

  it('interpolates between hours', () => {
    expect(paint(heatmap([75, 175], [75, 175]), 0.5)(0.5)).toBe(high)
  })

  it('accepts the last hour', () => {
    expect(paint(heatmap([25, 175], [25, 175]), 1)(0.5)).toBe(severe)
  })

  it('shows a single condition when asked', () => {
    expect(paint(heatmap([175, 175], [175, 175]), 0, 'rain')(0.5)).toBe(low)
  })

  it('skips pixels outside the corridor', () => {
    const data = heatmap([175, 175], [175, 175])
    const size = imageSize(data)
    const field = createHeatField(data, size, new Uint8Array(size.width * size.height))
    expect(field.pixels.length).toBe(0)
  })
})
