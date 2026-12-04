import {
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type IChartApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef } from "react";
import type { Bar } from "../api/types";

function css(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function toTime(isoDay: string): UTCTimestamp {
  return (Date.parse(`${isoDay}T00:00:00Z`) / 1000) as UTCTimestamp;
}

interface Props {
  bars: Bar[];
  /** Session the signal was computed for: marked on the chart. */
  signalDate?: string | null;
  signalLabel?: string;
  stopPrice?: number | null;
}

/** Daily candles with the signal's session and its ATR stop drawn on top. */
export function CandleChart({ bars, signalDate, signalLabel, stopPrice }: Props) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const chart: IChartApi = createChart(element, {
      height: 360,
      layout: {
        background: { type: ColorType.Solid, color: css("--panel") || "#ffffff" },
        textColor: css("--ink-muted") || "#56636e",
        fontFamily: css("--font-ui") || "system-ui",
      },
      grid: {
        vertLines: { color: css("--rule") || "#d5dbd6", style: LineStyle.Dotted },
        horzLines: { color: css("--rule") || "#d5dbd6", style: LineStyle.Dotted },
      },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: css("--rule") || "#d5dbd6" },
      timeScale: { borderColor: css("--rule") || "#d5dbd6" },
    });
    const series = chart.addCandlestickSeries({
      upColor: css("--long") || "#2e7d4f",
      downColor: css("--avoid") || "#9a3b3b",
      wickUpColor: css("--long") || "#2e7d4f",
      wickDownColor: css("--avoid") || "#9a3b3b",
      borderVisible: false,
    });
    series.setData(
      bars.map((b) => ({ time: toTime(b.date), open: b.open, high: b.high, low: b.low, close: b.close })),
    );
    if (signalDate && bars.some((b) => b.date === signalDate)) {
      series.setMarkers([
        {
          time: toTime(signalDate),
          position: "aboveBar",
          shape: "arrowDown",
          color: css("--source") || "#2f5da8",
          text: signalLabel ?? "Signal",
        },
      ]);
    }
    if (stopPrice) {
      series.createPriceLine({
        price: stopPrice,
        color: css("--unsourced") || "#b3261e",
        lineStyle: LineStyle.Dashed,
        lineWidth: 1,
        title: "Safety exit",
      });
    }
    chart.timeScale().fitContent();
    const resize = new ResizeObserver(([entry]) => {
      if (entry) chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
    });
    resize.observe(element);
    return () => {
      resize.disconnect();
      chart.remove();
    };
  }, [bars, signalDate, signalLabel, stopPrice]);

  return (
    <div
      ref={container}
      className="chart"
      role="img"
      aria-label={`Daily candles, ${bars.length} sessions${stopPrice ? `, stop at ${stopPrice}` : ""}`}
    />
  );
}
