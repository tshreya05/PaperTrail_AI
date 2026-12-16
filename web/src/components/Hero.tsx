import { ArrowRight, Link2, ShieldCheck, Sparkles, CheckCircle2 } from "lucide-react";
import { useApp } from "../state";
import { PassageSearch } from "./TopBar";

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

function Chip({ icon, title, sub }: { icon: React.ReactNode; title: string; sub: string }) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-white/80 bg-white/75 px-4 py-3 shadow-card backdrop-blur">
      {icon}
      <div className="leading-tight">
        <div className="text-[14px] font-semibold">{title}</div>
        <div className="text-[12px] text-muted">{sub}</div>
      </div>
    </div>
  );
}

/** Welcome, passage search and what the app does. */
export function Hero() {
  const { displayName, turns, openReading } = useApp();
  return (
    <section aria-label="Introduction" className="hero relative mt-6 grid items-center gap-6">
      <div className="relative z-10 min-w-0">
        <span className="mb-3 inline-flex items-center gap-1.5 rounded-xl border border-white/80 bg-white/60 px-3 py-1.5 text-[13px] font-semibold text-primary-dark shadow-card">
          <Sparkles size={14} /> AI-Powered Research Assistant
        </span>
        <h1 className="text-[34px] font-extrabold leading-tight tracking-tight min-[1200px]:text-[40px]">
          Welcome back, <span className="text-primary">{displayName}!</span> <span aria-hidden>👋</span>
        </h1>
        <p className="mt-1 text-[16px] text-ink/70">Turn your research papers into verified insights.</p>
        <div className="mt-5 max-w-[760px]">
          <PassageSearch />
        </div>
        {turns.length > 0 && (
          <button
            type="button"
            onClick={openReading}
            className="mt-4 inline-flex items-center gap-2 rounded-2xl border border-white/80 bg-white/70 px-4 py-2.5 text-sm font-medium text-primary-dark shadow-card hover:bg-white"
          >
            Return to reading mode ({turns.length} {turns.length === 1 ? "question" : "questions"}) <ArrowRight size={16} />
          </button>
        )}
      </div>
      <div className="hero-art pointer-events-none relative h-[230px]" aria-hidden>
        <div className="absolute inset-y-0 left-0 w-[58%]">
          <Illustration />
        </div>
        <div className="absolute right-0 top-1/2 flex w-[42%] min-w-[200px] -translate-y-1/2 flex-col gap-3">
          <Chip icon={<CheckCircle2 size={24} className="shrink-0 text-teal-600" />} title="Cited Answers" sub="with Sources" />
          <Chip icon={<ShieldCheck size={24} className="shrink-0 text-contradicts" />} title="Claim Verification" sub="Supported / Contradicted" />
          <Chip icon={<Link2 size={24} className="shrink-0 text-primary" />} title="Cross-Paper" sub="Evidence Map" />
        </div>
      </div>
    </section>
  );
}
