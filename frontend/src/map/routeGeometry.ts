import type { LonLat, Route } from '../lib/api'
import { routePath, thin } from '../lib/api'

function distance(a: LonLat, b: LonLat): number {
  return Math.hypot((a[0] - b[0]) * Math.cos((a[1] * Math.PI) / 180), a[1] - b[1])
}

/** Where the truck is after driving for `seconds`. */
export function truckPosition(route: Route, seconds: number): LonLat {
  const last = route.checkpoints.length - 1
  const stretch = route.checkpoints.findIndex((c, i) => i === last || seconds < c.covers.end_seconds)
  const { path, start_seconds, end_seconds } = route.checkpoints[stretch].covers
  const share = Math.min(Math.max((seconds - start_seconds) / (end_seconds - start_seconds || 1), 0), 1)

  const lengths = path.slice(1).map((point, i) => distance(path[i], point))
  let left = share * lengths.reduce((sum, length) => sum + length, 0)
  for (let i = 0; i < lengths.length; i++) {
    if (left <= lengths[i] && lengths[i] > 0) {
      const t = left / lengths[i]
      const [a, b] = [path[i], path[i + 1]]
      return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
    }
    left -= lengths[i]
  }
  return path[path.length - 1]
}

/** The point of a route farthest from all others: the clearest spot for its label. */
export function labelPosition(route: Route, others: Route[]): LonLat {
  const points = thin(routePath(route), 80)
  const rest = others.flatMap((other) => thin(routePath(other), 160))
  if (!rest.length) return points[Math.floor(points.length / 2)]
  let best = points[0]
  let farthest = -1
  for (const point of points) {
    const nearest = Math.min(...rest.map((other) => distance(point, other)))
    if (nearest > farthest) [best, farthest] = [point, nearest]
  }
  return best
}
