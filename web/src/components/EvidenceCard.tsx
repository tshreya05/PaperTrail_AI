import { ArrowRight, Network } from "lucide-react";
import { Cell, Pie, PieChart } from "recharts";
import { supportShare } from "../lib";
import { stanceOpenable, useApp } from "../state";
import type { EvidenceMap } from "../types";
import { STANCE_STYLE } from "../ui";
import { EvidenceRow } from "./EvidenceRows";

const EXPLAIN =
  "Supporting papers ÷ (supporting + contradicting papers). Papers that do not address the question are left out.";

export function Donut({ map, size = 150 }: { map: EvidenceMap | null; size?: number }) {
  const share = map ? supportShare(map) : null;
  const data = share === null ? [{ v: 1 }] : [{ v: share }, { v: 100 - share }];
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} title={EXPLAIN}>
      <PieChart width={size} height={size}>
        <Pie
          data={data}
          dataKey="v"
          innerRadius={size * 0.37}
          outerRadius={size * 0.48}
          startAngle={90}
          endAngle={-270}
          stroke="none"
          isAnimationActive={false}
          cornerRadius={share === null || share === 100 || share === 0 ? 0 : 6}
        >
          {data.map((_, i) => (
            <Cell key={i} fill={share !== null && i === 0 ? "#2FA89A" : "#E7E4F3"} />
          ))}
        </Pie>
      </PieChart>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <div className="text-[28px] font-bold leading-none">{share === null ? "—" : `${share}%`}</div>
        <div className="mt-1 max-w-[84px] text-[11px] leading-tight text-ink/80">Support among papers that address it</div>
      </div>
    </div>
  );
}

export function EvidenceCard() {
  const { evidence, setPage, busy, openStance } = useApp();
  const counts = evidence?.counts;
  const legend: [keyof typeof STANCE_STYLE, number | null][] = [
    ["supporting", counts ? counts.supporting : null],
    ["contradicting", counts ? counts.contradicting : null],
    ["not_addressing", counts ? counts.not_addressing : null],
  ];
  return (
    <section className="card !p-5 flex flex-col gap-3" aria-label="Cross-Paper Evidence Map">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-base font-bold">
          <Network size={20} className="text-primary" /> Cross-Paper Evidence Map
        </h2>
        <button type="button" onClick={() => setPage("map")} className="flex items-center gap-1 text-xs font-semibold text-primary hover:underline">
          View Details <ArrowRight size={13} />
        </button>
      </div>

      <div className="flex items-center gap-5">
        <Donut map={evidence} size={120} />
        <ul className="space-y-2 text-sm">
          {legend.map(([k, n]) => (
            <li key={k} className="flex items-center gap-3">
              <span className={`h-2.5 w-2.5 rounded-full ${STANCE_STYLE[k].dot}`} />
              <span className="w-[100px]">{STANCE_STYLE[k].label}</span>
              <span className="font-semibold">{n ?? "–"}</span>
            </li>
          ))}
        </ul>
      </div>

      {evidence ? (
        <div className="space-y-2" title={evidence.question}>
          
          {evidence.papers.slice(0, 3).map((p, i) => (
            <EvidenceRow
              key={p.document_id}
              paper={p}
              index={i}
              expandable={false}
              onOpen={() => (stanceOpenable(p) ? openStance(evidence, i) : setPage("map"))}
            />
          ))}
          {evidence.papers.length > 3 && (
            <button type="button" className="text-xs font-medium text-primary hover:underline" onClick={() => setPage("map")}>
              +{evidence.papers.length - 3} more papers
            </button>
          )}
        </div>
      ) : (
        <p className="rounded-xl bg-canvas p-4 text-sm text-muted">
          {busy?.kind === "map"
            ? "Building the evidence map…"
            : "Type a question and choose “Compare findings across papers” to see how each paper stands."}
        </p>
      )}
    </section>
  );
}
