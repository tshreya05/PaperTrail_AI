import { BarChart3, Compass, Cpu, ShieldCheck, Upload } from "lucide-react";
import { Area, AreaChart, ResponsiveContainer } from "recharts";
import { questionsPerDay } from "../lib";
import { useApp } from "../state";

function Stat({ value, label }: { value: number; label: string }) {
  return (
    <div className="flex-1 rounded-xl bg-canvas px-2 py-2 text-center" title={`${label}: ${value}`}>
      <div className="text-xl font-bold leading-tight">{value}</div>
      <div className="text-[11px] text-ink/70">{label}</div>
    </div>
  );
}

export function ActivityCard() {
  const { runs, docs } = useApp();
  const asked = runs.filter((r) => r.mode.startsWith("answer")).length;
  const verified = runs.reduce((n, r) => n + r.claims_supported, 0);
  const series = questionsPerDay(runs);
  return (
    <section className="card !p-4" aria-label="Your Research Activity">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-bold">
        <BarChart3 size={16} className="text-primary" /> Your Research Activity
      </h2>
      <div className="flex items-center gap-3">
        <div className="flex flex-1 gap-2">
          <Stat value={asked} label="Questions Asked" />
          <Stat value={docs.length} label="Papers Analyzed" />
          <Stat value={verified} label="Claims Verified" />
        </div>
        <div className="h-14 w-[140px] shrink-0" role="img" aria-label="Questions asked per day, last 14 days">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={series} margin={{ top: 4, right: 0, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id="spark" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" stopColor="#5B3FD9" stopOpacity={0.25} />
                  <stop offset="1" stopColor="#5B3FD9" stopOpacity={0} />
                </linearGradient>
              </defs>
              <Area type="monotone" dataKey="n" stroke="#5B3FD9" strokeWidth={2} fill="url(#spark)" isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </section>
  );
}

export function QuickActions() {
  const app = useApp();
  const items = [
    { label: "Upload Papers", icon: Upload, onClick: () => app.setUploadOpen(true) },
    { label: "View Evaluation", icon: BarChart3, onClick: () => app.setPage("eval") },
    { label: "Evidence Map", icon: Compass, onClick: () => app.setPage("map") },
  ];
  return (
    <section className="card !p-4" aria-label="Quick Actions">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-bold">
        <span className="text-primary">⚡</span> Quick Actions
      </h2>
      <div className="grid grid-cols-3 gap-2">
        {items.map(({ label, icon: Icon, onClick }) => (
          <button
            key={label}
            type="button"
            onClick={onClick}
            className="flex flex-col items-center gap-1.5 rounded-xl bg-violet-50 px-2 py-3 text-[11px] font-medium text-primary-dark hover:bg-violet-100"
          >
            <Icon size={18} />
            {label}
          </button>
        ))}
      </div>
    </section>
  );
}

export function LocalCard() {
  const { health, setLimitationsOpen } = useApp();
  return (
    <section
      className="relative overflow-hidden rounded-2xl border border-line p-5 shadow-card"
      style={{ background: "linear-gradient(120deg, #F3EFFF, #E4DBFF)" }}
      aria-label="Runs 100% locally"
    >
      <h2 className="mb-1 flex items-center gap-2 text-sm font-bold text-primary-dark">
        <ShieldCheck size={16} /> Runs 100% locally
      </h2>
      <p className="mb-3 max-w-[210px] text-[12px] leading-snug text-ink/80">
        <Cpu size={12} className="mr-1 inline" />
        {health ? health.llm_model : "Local model"}. Your papers and questions stay on this computer.
      </p>
      <button
        type="button"
        onClick={() => setLimitationsOpen(true)}
        className="rounded-lg bg-primary-dark px-4 py-2 text-xs font-semibold text-white hover:bg-primary"
      >
        View limitations →
      </button>
    </section>
  );
}

export function BottomRow() {
  return (
    <div className="grid grid-cols-1 gap-5 min-[1100px]:grid-cols-[1.35fr_1fr_1fr]">
      <ActivityCard />
      <QuickActions />
      <LocalCard />
    </div>
  );
}
