"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { displayMetric } from "../../evaluation/presentation";

export function RetrievalChart({ data, label }: { data: { name: string; score: number }[]; label: string }) {
  if (!data.length) return <p className="empty-chart">Chart unavailable for {label}. See the retrieval table for coverage.</p>;
  return (
    // The adjacent exact-value table includes all plotted values and missing observations.
    <div className="chart" aria-hidden="true">
      <ResponsiveContainer width="100%" height={210}>
        <BarChart data={data} margin={{ top: 12, right: 8, bottom: 4, left: -22 }} accessibilityLayer={false}>
          <CartesianGrid vertical={false} stroke="#34343d" />
          <XAxis dataKey="name" tick={{ fill: "#d4d4d8", fontSize: 12 }} tickLine={false} axisLine={false} />
          <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tick={{ fill: "#d4d4d8", fontSize: 11 }} tickLine={false} axisLine={false} />
          <Tooltip cursor={{ fill: "#27272a" }} contentStyle={{ background: "#18181b", borderColor: "#454552" }}
            itemStyle={{ color: "#fafafa" }} formatter={(value) => [displayMetric(Number(value)), label]} />
          <Bar dataKey="score" radius={[4, 4, 0, 0]} maxBarSize={84} isAnimationActive={false}>
            {data.map(({ name }) => <Cell key={name} fill="#818cf8" />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
