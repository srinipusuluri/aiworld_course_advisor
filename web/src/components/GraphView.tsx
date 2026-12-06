import { useEffect, useMemo, useState } from 'react';
import { friendlyMessage } from '../api';
import type { AdvisorClient, GraphNode, GraphNodeType, StudentGraph } from '../api';

const COL: Record<GraphNodeType, number> = { Student: 0, Background: 1, Skill: 1, Role: 1, Program: 2 };
const W = 560;
const ROW = 46;
const X = [70, 280, 490];

function clip(s: string, n = 22): string {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}

interface Pos { x: number; y: number; n: GraphNode }

function layout(g: StudentGraph): { pos: Map<string, Pos>; height: number } {
  const cols: GraphNode[][] = [[], [], []];
  for (const n of g.nodes) cols[COL[n.type]]?.push(n);
  const order = new Map<string, number>();
  for (const e of g.edges) if (e.type === 'RECOMMENDED') order.set(e.target, e.order ?? 99);
  cols[2]?.sort((a, b) => (order.get(a.id) ?? 100) - (order.get(b.id) ?? 100));
  const rows = Math.max(1, ...cols.map((c) => c.length));
  const height = rows * ROW + 20;
  const pos = new Map<string, Pos>();
  cols.forEach((c, ci) => {
    const gap = height / (c.length + 1);
    c.forEach((n, i) => pos.set(n.id, { x: X[ci] ?? 0, y: gap * (i + 1), n }));
  });
  return { pos, height };
}

export default function GraphView({ client, studentId, threadId, version }: { client: AdvisorClient; studentId: string; threadId: string; version: number }) {
  const [graph, setGraph] = useState<StudentGraph | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const ctl = new AbortController();
    client.graph(studentId, threadId, ctl.signal).then((g) => { setErr(null); setGraph(g); }, (e: unknown) => { if (!ctl.signal.aborted) setErr(friendlyMessage(e)); });
    return () => ctl.abort();
  }, [client, studentId, threadId, version]);

  const lay = useMemo(() => (graph ? layout(graph) : null), [graph]);
  if (err) return <p className="err" role="alert">{err}</p>;
  if (!graph || !lay) return <p className="muted">Loading graph...</p>;
  if (graph.nodes.length <= 1) return <p className="muted">The graph fills in as the advisor learns about you.</p>;
  const label = (id: string) => lay.pos.get(id)?.n.label ?? id;
  return (
    <figure className="graph">
      <svg viewBox={`0 0 ${W} ${lay.height}`} role="img" aria-label="How you connect to your background, goal and recommended programs">
        {graph.edges.map((e, i) => {
          const a = lay.pos.get(e.source), b = lay.pos.get(e.target);
          if (!a || !b) return null;
          return (
            <g key={i} className={`edge ${e.type}`}>
              <line x1={a.x + 55} y1={a.y} x2={b.x - 55} y2={b.y} />
              {e.type === 'RECOMMENDED' && e.order !== undefined && <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 3}>{e.order}</text>}
            </g>
          );
        })}
        {[...lay.pos.values()].map(({ x, y, n }) => (
          <g key={n.id} className={`node ${n.type}`} transform={`translate(${x},${y})`}>
            <rect x={-55} y={-14} width={110} height={28} rx={9} />
            <text textAnchor="middle" dy="4">{clip(n.label)}<title>{n.label}</title></text>
          </g>
        ))}
      </svg>
      <figcaption>
        <ul className="plain small">
          {graph.edges.map((e, i) => <li key={i}>{label(e.source)} &rarr; {e.type.replace(/_/g, ' ').toLowerCase()}{e.order ? ` #${e.order}` : ''} &rarr; {label(e.target)}</li>)}
        </ul>
      </figcaption>
    </figure>
  );
}
