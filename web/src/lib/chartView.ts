// SPDX-License-Identifier: Apache-2.0
// The chart card's geometry: the value axis and its round ticks, where each
// point or bar lands, which x labels fit, and the few values worth printing
// (the high of the first series, the low of the last). Pure, so it's tested
// without a browser; ChartTakeover only draws what this says.

export interface Series {
  name: string;
  values: (number | null)[];
}

export interface Box {
  width: number;
  height: number;
  /** Room kept for the axis labels: left of and below the plot. */
  left: number;
  bottom: number;
  top: number;
  right: number;
  /** The least room each x label needs, px (its text and a gap). */
  labelGap?: number;
}

export interface Point {
  i: number;
  x: number;
  y: number;
  v: number;
}

export interface Bar {
  x: number;
  y: number;
  w: number;
  h: number;
  /** Its value, printed on it when there are few enough bars to read. */
  label: string;
}

export interface ChartView {
  ticks: { y: number; label: string }[];
  labels: { x: number; label: string }[];
  /** Per series: its line as runs of points (a gap breaks a run); none for bars. */
  runs: Point[][][];
  /** Per series: its bars ("bar" style only). */
  bars: Bar[][];
  /** The values printed on the chart. */
  callouts: {
    x: number;
    y: number;
    label: string;
    series: number;
    above: boolean;
  }[];
  baseline: number;
  /** Bars small enough in number to print each one's value. */
  labelled: boolean;
}

/** Round tick values covering [lo, hi], about `count` of them. */
export function niceTicks(lo: number, hi: number, count = 4): number[] {
  if (hi - lo < 1e-9) {
    const pad = Math.abs(hi) * 0.1 || 1;
    lo -= pad;
    hi += pad;
  }
  const raw = (hi - lo) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw)!;
  const first = Math.floor(lo / step + 1e-9) * step;
  const out: number[] = [];
  for (let t = first; t < hi + step - 1e-9; t += step) {
    out.push(Number(t.toFixed(10)));
  }
  return out;
}

/** "74°", "$182.40", "12%", "3.2 in". */
export function format(v: number, unit: string, decimals: number): string {
  const n = v.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (unit === "$") return v < 0 ? `-$${n.slice(1)}` : `$${n}`;
  if (!unit || unit === "°" || unit === "%") return `${n}${unit}`;
  return `${n} ${unit}`;
}

/** Decimals that tell the ticks apart: none for 70 / 75 / 80, one for 2.5. */
export function decimalsFor(step: number): number {
  let d = 0;
  while (d < 3 && Math.abs(step * 10 ** d - Math.round(step * 10 ** d)) > 1e-6)
    d++;
  return d;
}

export function chartView(
  x: string[],
  series: Series[],
  style: "line" | "bar",
  unit: string,
  box: Box,
): ChartView {
  const all = series
    .flatMap((s) => s.values)
    .filter((v): v is number => v != null);
  let lo = Math.min(...all);
  let hi = Math.max(...all);
  // Bars stand on zero; a line keeps its own range so a 2° swing shows.
  if (style === "bar") {
    lo = Math.min(0, lo);
    hi = Math.max(0, hi);
  }
  const ticks = niceTicks(lo, hi);
  const t0 = ticks[0]!;
  const t1 = ticks[ticks.length - 1]!;
  const decimals = decimalsFor(ticks.length > 1 ? ticks[1]! - t0 : 1);
  const plotW = Math.max(1, box.width - box.left - box.right);
  const plotH = Math.max(1, box.height - box.top - box.bottom);
  const yOf = (v: number) => box.top + plotH * (1 - (v - t0) / (t1 - t0 || 1));
  const n = x.length;
  // A line runs edge to edge; bars sit in a band each.
  const band = plotW / n;
  const xOf = (i: number) =>
    style === "bar"
      ? box.left + band * (i + 0.5)
      : box.left + (n > 1 ? (plotW * i) / (n - 1) : plotW / 2);

  const every = Math.max(
    1,
    Math.ceil(n / Math.max(2, Math.floor(plotW / (box.labelGap ?? 90)))),
  );
  const labels = x
    .map((label, i) => ({ x: xOf(i), label, i }))
    .filter(
      ({ i }) =>
        i % every === 0 ||
        (style === "line" && i === n - 1 && (n - 1) % every > every / 2),
    )
    .map(({ x, label }) => ({ x, label }));

  const runs = series.map((s) => {
    if (style === "bar") return [];
    const out: Point[][] = [];
    let run: Point[] = [];
    s.values.forEach((v, i) => {
      if (v == null) {
        if (run.length) out.push(run);
        run = [];
        return;
      }
      run.push({ i, x: xOf(i), y: yOf(v), v });
    });
    if (run.length) out.push(run);
    return out;
  });

  const zero = yOf(Math.max(t0, Math.min(t1, 0)));
  const barW = (band * 0.72) / series.length;
  const bars =
    style === "bar"
      ? series.map((s, k) =>
          s.values.flatMap((v, i) => {
            if (v == null) return [];
            const y = yOf(v);
            const left = xOf(i) - (band * 0.72) / 2 + k * barW;
            return [
              {
                x: left + barW * 0.08,
                y: Math.min(y, zero),
                w: barW * 0.84,
                h: Math.abs(zero - y),
                label: format(v, unit, decimals),
              },
            ];
          }),
        )
      : series.map(() => []);

  // The high of the first series and the low of the last: "74°" over
  // Thursday, "49°" under Friday. One series gets both.
  const callouts: ChartView["callouts"] = [];
  const pick = (k: number, high: boolean) => {
    const vals = series[k]!.values;
    let best = -1;
    vals.forEach((v, i) => {
      if (v == null) return;
      if (best < 0 || (high ? v > vals[best]! : v < vals[best]!)) best = i;
    });
    if (best < 0) return;
    const v = vals[best]!;
    const at =
      style === "bar"
        ? xOf(best) - (band * 0.72) / 2 + (k + 0.5) * barW
        : xOf(best);
    callouts.push({
      x: at,
      y: yOf(v),
      label: format(v, unit, decimals),
      series: k,
      above: high,
    });
  };
  // A few bars carry their own values; then the extremes needn't repeat them.
  const labelled = style === "bar" && n * series.length <= 14;
  if (!labelled) {
    pick(0, true);
    if (series.length > 1 || style === "line") pick(series.length - 1, false);
  }

  return {
    ticks: ticks.map((t) => ({ y: yOf(t), label: format(t, unit, decimals) })),
    labels,
    runs,
    bars,
    callouts,
    baseline: zero,
    labelled,
  };
}
