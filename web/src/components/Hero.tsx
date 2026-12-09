import { ArrowRight, Link2, ShieldCheck, Sparkles, CheckCircle2 } from "lucide-react";
import { useApp } from "../state";

function Illustration() {
  return (
    <svg viewBox="0 0 360 230" className="h-full w-full" role="img" aria-label="Stack of documents with a magnifying glass">
      <defs>
        <linearGradient id="docA" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#8B6CF0" />
          <stop offset="1" stopColor="#5B3FD9" />
        </linearGradient>
        <linearGradient id="docB" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFFFFF" />
          <stop offset="1" stopColor="#E7E0FF" />
        </linearGradient>
        <linearGradient id="lens" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFFFFF" stopOpacity="0.9" />
          <stop offset="1" stopColor="#C4B5FD" stopOpacity="0.55" />
        </linearGradient>
        <linearGradient id="rim" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#6D4BE8" />
          <stop offset="1" stopColor="#3B1F9E" />
        </linearGradient>
      </defs>
      <ellipse cx="190" cy="205" rx="130" ry="16" fill="#C4B5FD" opacity="0.45" />
      <ellipse cx="190" cy="205" rx="90" ry="9" fill="#A78BFA" opacity="0.35" />
      {/* back documents */}
      <g transform="rotate(-9 130 110)">
        <rect x="62" y="38" width="118" height="150" rx="12" fill="url(#docA)" />
      </g>
      <g transform="rotate(-4 150 110)">
        <rect x="84" y="30" width="122" height="156" rx="12" fill="#B9A6FA" />
      </g>
      {/* front document */}
      <g transform="rotate(4 170 100)">
        <rect x="104" y="20" width="130" height="166" rx="12" fill="url(#docB)" stroke="#DDD3FF" />
        <rect x="120" y="40" width="56" height="8" rx="4" fill="#7C5CE6" />
        {[62, 76, 90, 104, 118, 132, 146].map((y, i) => (
          <rect key={y} x="120" y={y} width={i % 3 === 2 ? 70 : 98} height="6" rx="3" fill="#D5CBF8" />
        ))}
      </g>
      {/* magnifying glass */}
      <line x1="262" y1="138" x2="306" y2="186" stroke="url(#rim)" strokeWidth="16" strokeLinecap="round" />
      <circle cx="236" cy="110" r="46" fill="url(#lens)" stroke="url(#rim)" strokeWidth="11" />
      <path d="M212 96 q10 -16 28 -16" stroke="#fff" strokeWidth="5" fill="none" strokeLinecap="round" opacity="0.9" />
      {/* sparkles */}
      {[
        [60, 70, 9],
        [318, 56, 7],
        [296, 22, 5],
        [40, 160, 6],
        [200, 8, 6],
      ].map(([x, y, r]) => (
        <path
          key={`${x}-${y}`}
          d={`M${x} ${y - r} Q${x} ${y} ${x + r} ${y} Q${x} ${y} ${x} ${y + r} Q${x} ${y} ${x - r} ${y} Q${x} ${y} ${x} ${y - r}Z`}
          fill="#8B6CF0"
        />
      ))}
    </svg>
  );
}

function Chip({ icon, children, className }: { icon: React.ReactNode; children: React.ReactNode; className: string }) {
  return (
    <div className={`absolute flex items-center gap-2.5 rounded-2xl border border-white/80 bg-white/70 px-3 py-2 text-[12px] font-medium leading-tight shadow-card backdrop-blur ${className}`}>
      {icon}
      <span>{children}</span>
    </div>
  );
}

export function Hero() {
  const app = useApp();
  return (
    <section
      aria-label="Introduction"
      className="relative mt-4 overflow-hidden rounded-2xl border border-line px-7 py-5 shadow-card min-h-[150px]"
      style={{ background: "linear-gradient(110deg, #EDE9FE 0%, #E9E3FF 100%)" }}
    >
      <div className="relative z-10 max-w-[520px]">
        <span className="mb-3 inline-flex items-center gap-1.5 rounded-lg bg-white/60 px-3 py-1 text-xs font-semibold text-primary">
          <Sparkles size={13} /> AI-Powered Research Assistant
        </span>
        <h2 className="text-[28px] font-bold leading-tight">
          Ask. Verify. <span className="text-primary">Explore.</span>
        </h2>
        <p className="mt-2 max-w-[420px] text-[15px] text-ink/80">
          Get grounded answers with citations, verify claims, and explore cross-paper evidence.
        </p>
        <button
          type="button"
          className="mt-3 inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-primary-dark to-primary px-5 py-2.5 text-sm font-semibold text-white shadow-lg hover:opacity-95"
          onClick={() => {
            app.setPage("workspace");
            setTimeout(app.focusQuestion, 0);
          }}
        >
          <Sparkles size={16} /> Start a Research Question <ArrowRight size={16} />
        </button>
      </div>
      <div className="pointer-events-none absolute inset-y-0 right-0 hidden w-[62%] min-[1100px]:block" aria-hidden={false}>
        <div className="absolute left-[8%] top-[6%] h-[88%] w-[44%]">
          <Illustration />
        </div>
        <Chip className="right-[14%] top-[12%]" icon={<CheckCircle2 size={22} className="text-teal-600" />}>
          Cited Answers
          <br />
          with Sources
        </Chip>
        <Chip className="right-[6%] top-[38%]" icon={<ShieldCheck size={22} className="text-contradicts" />}>
          Claim Verification
          <br />
          <span className="text-[10px] font-normal text-muted">(Supported / Contradicted)</span>
        </Chip>
        <Chip className="right-[16%] top-[64%]" icon={<Link2 size={22} className="text-primary" />}>
          Cross-Paper
          <br />
          Evidence Map
        </Chip>
      </div>
    </section>
  );
}
