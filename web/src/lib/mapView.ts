// SPDX-License-Identifier: Apache-2.0
// The map card's geometry: the zoom that fits its places, the slippy tiles
// that cover the screen at that zoom, and where a lat/lon lands on it. Pure,
// so it's tested without a browser; the card only positions what this says.

/** CSS pixels per tile. Esri serves 256 px tiles; shown at 1.5x, street and
 *  place names read from across the kitchen. */
export const TILE = 384;
export const MIN_ZOOM = 3;
/** Esri's Dark Gray Canvas stops at 16; one place alone sits a step out
 *  from its street. */
export const MAX_ZOOM = 16;
export const SINGLE_ZOOM = 15;

const BASE =
  "https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile";
const LABELS =
  "https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile";
const ROADS =
  "https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile";

export type LatLon = readonly [number, number];

export interface Tile {
  key: string;
  left: number;
  top: number;
  base: string;
  roads: string;
  labels: string;
}

export interface MapView {
  zoom: number;
  tiles: Tile[];
  /** Screen position (CSS px from the map's top left) of a point. */
  project: (p: LatLon) => { x: number; y: number };
}

/** World pixel coordinates of a point at `zoom` (TILE px per tile). */
export function worldPx(p: LatLon, zoom: number): [number, number] {
  const [lat, lon] = p;
  const n = 2 ** zoom * TILE;
  const x = ((lon + 180) / 360) * n;
  const rad = (Math.max(-85, Math.min(85, lat)) * Math.PI) / 180;
  const y = ((1 - Math.asinh(Math.tan(rad)) / Math.PI) / 2) * n;
  return [x, y];
}

/** The closest zoom at which every point fits inside the box, with `pad`
 *  px kept clear on each side for the pins' labels. */
export function fitZoom(
  points: LatLon[],
  width: number,
  height: number,
  pad: { x: number; y: number },
): number {
  if (points.length === 0) return SINGLE_ZOOM;
  const lats = points.map((p) => p[0]);
  const lons = points.map((p) => p[1]);
  const spanLat = Math.max(...lats) - Math.min(...lats);
  const spanLon = Math.max(...lons) - Math.min(...lons);
  if (spanLat < 1e-4 && spanLon < 1e-4) return SINGLE_ZOOM;
  const room = {
    w: Math.max(1, width - 2 * pad.x),
    h: Math.max(1, height - 2 * pad.y),
  };
  for (let z = MAX_ZOOM; z > MIN_ZOOM; z--) {
    const [x0, y0] = worldPx([Math.max(...lats), Math.min(...lons)], z);
    const [x1, y1] = worldPx([Math.min(...lats), Math.max(...lons)], z);
    if (x1 - x0 <= room.w && y1 - y0 <= room.h) return z;
  }
  return MIN_ZOOM;
}

/** Everything the card draws for `points` on a `width` x `height` map. */
export function mapView(
  points: LatLon[],
  width: number,
  height: number,
  pad = { x: 160, y: 90 },
): MapView {
  const zoom = fitZoom(points, width, height, pad);
  const xs = points.map((p) => worldPx(p, zoom)[0]);
  const ys = points.map((p) => worldPx(p, zoom)[1]);
  const cx = xs.length ? (Math.min(...xs) + Math.max(...xs)) / 2 : 0;
  const cy = ys.length ? (Math.min(...ys) + Math.max(...ys)) / 2 : 0;
  const left = cx - width / 2;
  const top = cy - height / 2;
  const n = 2 ** zoom;
  const tiles: Tile[] = [];
  const tx0 = Math.floor(left / TILE);
  const tx1 = Math.floor((left + width) / TILE);
  const ty0 = Math.max(0, Math.floor(top / TILE));
  const ty1 = Math.min(n - 1, Math.floor((top + height) / TILE));
  for (let ty = ty0; ty <= ty1; ty++) {
    for (let tx = tx0; tx <= tx1; tx++) {
      const wx = ((tx % n) + n) % n; // across the antimeridian
      const path = `${zoom}/${ty}/${wx}`;
      tiles.push({
        key: `${tx}/${ty}`,
        left: tx * TILE - left,
        top: ty * TILE - top,
        base: `${BASE}/${path}`,
        roads: `${ROADS}/${path}`,
        labels: `${LABELS}/${path}`,
      });
    }
  }
  return {
    zoom,
    tiles,
    project: (p) => {
      const [x, y] = worldPx(p, zoom);
      return { x: x - left, y: y - top };
    },
  };
}

/** Thin a long route to about `max` points for the SVG (the ends kept). */
export function thin(route: LatLon[], max = 400): LatLon[] {
  if (route.length <= max) return route;
  const step = (route.length - 1) / (max - 1);
  return Array.from({ length: max }, (_, i) => route[Math.round(i * step)]!);
}
