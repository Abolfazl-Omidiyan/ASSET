"use client";

import { useMemo } from "react";

interface ChartData {
  type: string;
  title: string;
  data: Array<{ label: string; value: number }>;
  x_axis?: string;
  y_axis?: string;
}

function parseVisual(body: string): ChartData | null {
  const visualMatch = body.match(/##\s*Visual\s*\n([\s\S]*?)(?=\n##\s|$)/i);
  if (!visualMatch) return null;
  const section = visualMatch[1];
  // Try to find a JSON code block
  const jsonMatch = section.match(/```(?:json)?\s*([\s\S]*?)```/);
  const raw = jsonMatch ? jsonMatch[1].trim() : section.trim();
  try {
    const parsed = JSON.parse(raw);
    if (parsed && Array.isArray(parsed.data)) {
      return {
        type: String(parsed.type || "bar").toLowerCase(),
        title: String(parsed.title || ""),
        data: parsed.data.map((d: { label?: string; value?: number }) => ({
          label: String(d.label ?? ""),
          value: Number(d.value ?? 0),
        })),
        x_axis: parsed.x_axis,
        y_axis: parsed.y_axis,
      };
    }
  } catch {
    /* not valid JSON */
  }
  return null;
}

function BarChart({ data, title, y_axis }: { data: ChartData["data"]; title: string; y_axis?: string }) {
  const maxVal = Math.max(...data.map((d) => d.value), 1);
  const barWidth = 40;
  const gap = 12;
  const chartHeight = 160;
  const totalWidth = data.length * (barWidth + gap) - gap + 40;

  return (
    <svg viewBox={`0 0 ${totalWidth} ${chartHeight + 40}`} className="w-full max-w-lg">
      {title && (
        <text x={totalWidth / 2} y={16} textAnchor="middle" className="fill-foreground text-xs font-bold">
          {title}
        </text>
      )}
      {data.map((d, i) => {
        const barH = (d.value / maxVal) * (chartHeight - 20);
        const x = 20 + i * (barWidth + gap);
        const y = chartHeight - barH;
        return (
          <g key={i}>
            <rect x={x} y={y} width={barWidth} height={barH} rx={4} className="fill-brand" />
            <text x={x + barWidth / 2} y={y - 4} textAnchor="middle" className="fill-foreground text-[9px] font-semibold">
              {d.value}
            </text>
            <text x={x + barWidth / 2} y={chartHeight + 14} textAnchor="middle" className="fill-muted text-[8px]">
              {d.label.length > 8 ? d.label.slice(0, 7) + "…" : d.label}
            </text>
          </g>
        );
      })}
      {y_axis && (
        <text x={8} y={chartHeight / 2} textAnchor="middle" transform={`rotate(-90 8 ${chartHeight / 2})`} className="fill-muted text-[8px]">
          {y_axis}
        </text>
      )}
    </svg>
  );
}

function LineChart({ data, title, y_axis }: { data: ChartData["data"]; title: string; y_axis?: string }) {
  const maxVal = Math.max(...data.map((d) => d.value), 1);
  const minVal = Math.min(...data.map((d) => d.value), 0);
  const range = maxVal - minVal || 1;
  const chartHeight = 160;
  const pointGap = 50;
  const totalWidth = data.length * pointGap + 40;

  const points = data.map((d, i) => ({
    x: 20 + i * pointGap,
    y: chartHeight - ((d.value - minVal) / range) * (chartHeight - 20),
  }));

  const pathD = points.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x} ${p.y}`).join(" ");

  return (
    <svg viewBox={`0 0 ${totalWidth} ${chartHeight + 40}`} className="w-full max-w-lg">
      {title && (
        <text x={totalWidth / 2} y={16} textAnchor="middle" className="fill-foreground text-xs font-bold">
          {title}
        </text>
      )}
      <path d={pathD} fill="none" className="stroke-brand" strokeWidth={2} />
      {points.map((p, i) => (
        <g key={i}>
          <circle cx={p.x} cy={p.y} r={4} className="fill-brand" />
          <text x={p.x} y={p.y - 8} textAnchor="middle" className="fill-foreground text-[9px] font-semibold">
            {data[i].value}
          </text>
          <text x={p.x} y={chartHeight + 14} textAnchor="middle" className="fill-muted text-[8px]">
            {data[i].label.length > 8 ? data[i].label.slice(0, 7) + "…" : data[i].label}
          </text>
        </g>
      ))}
    </svg>
  );
}

function PieChart({ data, title }: { data: ChartData["data"]; title: string }) {
  const total = data.reduce((sum, d) => sum + d.value, 0) || 1;
  const colors = ["fill-brand", "fill-accent", "fill-success", "fill-warning", "fill-danger"];
  const radius = 60;
  const cx = 80;
  const cy = 80;

  const slices = data.reduce<Array<{
    path: string;
    color: string;
    label: string;
    value: number;
    pct: number;
    startAngle: number;
    endAngle: number;
  }>>((acc, d, i) => {
    const prevCumulative = acc.reduce((sum, sl) => sum + sl.value, 0);
    const startAngle = (prevCumulative / total) * 2 * Math.PI;
    const endCumulative = prevCumulative + d.value;
    const endAngle = (endCumulative / total) * 2 * Math.PI;
    const largeArc = endAngle - startAngle > Math.PI ? 1 : 0;
    const x1 = cx + radius * Math.cos(startAngle);
    const y1 = cy + radius * Math.sin(startAngle);
    const x2 = cx + radius * Math.cos(endAngle);
    const y2 = cy + radius * Math.sin(endAngle);
    acc.push({
      path: `M ${cx} ${cy} L ${x1} ${y1} A ${radius} ${radius} 0 ${largeArc} 1 ${x2} ${y2} Z`,
      color: colors[i % colors.length],
      label: d.label,
      value: d.value,
      pct: Math.round((d.value / total) * 100),
      startAngle,
      endAngle,
    });
    return acc;
  }, []);

  return (
    <svg viewBox="0 0 200 180" className="w-full max-w-xs">
      {title && (
        <text x={100} y={14} textAnchor="middle" className="fill-foreground text-xs font-bold">
          {title}
        </text>
      )}
      {slices.map((s, i) => (
        <path key={i} d={s.path} className={s.color} opacity={0.85} />
      ))}
      {slices.map((sl, i) => {
        const midAngle = (sl.startAngle + sl.endAngle) / 2;
        const lx = cx + (radius + 18) * Math.cos(midAngle);
        const ly = cy + (radius + 18) * Math.sin(midAngle);
        return (
          <text key={`l-${i}`} x={lx} y={ly} textAnchor="middle" className="fill-muted text-[8px]">
            {sl.label} ({sl.pct}%)
          </text>
        );
      })}
    </svg>
  );
}

export function MiniAppChart({ body }: { body: string }) {
  const chart = useMemo(() => parseVisual(body), [body]);
  if (!chart || chart.data.length === 0) return null;

  return (
    <div className="rounded-2xl border border-border bg-surface-2 p-4">
      {chart.type === "line" ? (
        <LineChart data={chart.data} title={chart.title} y_axis={chart.y_axis} />
      ) : chart.type === "pie" ? (
        <PieChart data={chart.data} title={chart.title} />
      ) : (
        <BarChart data={chart.data} title={chart.title} y_axis={chart.y_axis} />
      )}
      {chart.x_axis && (
        <p className="mt-1 text-center text-[10px] text-muted">{chart.x_axis}</p>
      )}
    </div>
  );
}
