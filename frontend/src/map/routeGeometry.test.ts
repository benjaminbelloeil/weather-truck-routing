import { expect, it } from 'vitest'
import type { Checkpoint, LonLat, Route } from '../lib/api'
import { labelPosition, truckPosition } from './routeGeometry'

const stretch = (start: number, end: number, path: LonLat[]) =>
  ({ covers: { miles: 1, start_seconds: start, end_seconds: end, path } }) as Checkpoint

const route = (...checkpoints: Checkpoint[]) => ({ checkpoints }) as Route

const trip = route(
  stretch(0, 100, [
    [-100, 0],
    [-99, 0],
  ]),
  stretch(100, 400, [
    [-99, 0],
    [-98.5, 0],
    [-98, 0],
  ]),
)

it('moves the truck at the speed of each stretch', () => {
  expect(truckPosition(trip, 50)[0]).toBeCloseTo(-99.5)
  expect(truckPosition(trip, 250)[0]).toBeCloseTo(-98.5)
  expect(truckPosition(trip, 325)[0]).toBeCloseTo(-98.25)
})

it('keeps the truck at the destination after arrival', () => {
  expect(truckPosition(trip, 9999)).toEqual([-98, 0])
})

it('labels a route where it differs most from the others', () => {
  const detour = route(
    stretch(0, 100, [
      [-100, 0],
      [-99, 1],
      [-98, 0],
    ]),
  )
  expect(labelPosition(detour, [trip])).toEqual([-99, 1])
})
