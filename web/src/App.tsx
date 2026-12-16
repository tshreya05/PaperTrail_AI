import { AskCard } from "./components/AskCard";
import { BottomRow } from "./components/BottomRow";
import { EvidenceCard } from "./components/EvidenceCard";
import { Hero } from "./components/Hero";
import { Modals } from "./components/Modals";
import { ReadingView } from "./components/ReadingView";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { EvaluationPage, EvidencePage, PapersPage, SettingsPage } from "./pages/Pages";
import { AppProvider, useApp } from "./state";

function Dashboard() {
  const { reading, turns, openReading } = useApp();
  if (reading) return <ReadingView />;
  return (
    <div className="dash motion-safe:animate-fade-in">
      {turns.length > 0 && (
        <button
          type="button"
          onClick={openReading}
          className="mb-3 rounded-lg border border-line bg-white px-3 py-1.5 text-sm font-medium text-primary-dark shadow-card hover:bg-violet-50"
        >
          Return to reading mode ({turns.length} {turns.length === 1 ? "question" : "questions"}) →
        </button>
      )}
      <Hero />
      {/* Two columns only when the cards themselves have room (container query in index.css). */}
      <div className="dash-grid mt-4 grid grid-cols-1 items-start gap-4">
        <AskCard />
        <EvidenceCard />
      </div>
      <div className="mt-4">
        <BottomRow />
      </div>
    </div>
  );
}

function Shell() {
  const { page, healthDown, health } = useApp();
  const index = health?.index;
  return (
    <div className="flex min-h-screen bg-glow">
      <Sidebar />
      <main className="h-screen min-w-0 flex-1 overflow-y-auto px-8 py-4">
        {healthDown && (
          <div role="alert" className="mb-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">
            Cannot reach the PaperTrail API. Start it with scripts\start.ps1.
          </div>
        )}
        {!healthDown && index?.state === "reindexing" && (
          <div role="status" className="mb-4 rounded-lg bg-unaddressed-bg px-4 py-2 text-sm text-ink">
            The search model changed, so your papers are being re-indexed ({index.total ? `${index.done}/${index.total} done` : "starting"}). Asking
            questions and changing papers will work again when it finishes. This happens once.
          </div>
        )}
        {!healthDown && index?.state === "error" && (
          <div role="alert" className="mb-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">
            Re-indexing for the new search model failed: {index.error}. Restart the API to try again.
          </div>
        )}
        <TopBar />
        <div className={page === "workspace" ? "" : "mt-6"}>
          {page === "workspace" && <Dashboard />}
          {page === "papers" && <PapersPage />}
          {page === "map" && <EvidencePage />}
          {page === "eval" && <EvaluationPage />}
          {page === "settings" && <SettingsPage />}
        </div>
      </main>
      <Modals />
    </div>
  );
}

export default function App() {
  return (
    <AppProvider>
      <Shell />
    </AppProvider>
  );
}
