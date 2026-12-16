import { AskCard } from "./components/AskCard";
import { ActivityCard, LocalCard, QuickActions } from "./components/BottomRow";
import { EvidenceCard } from "./components/EvidenceCard";
import { Hero } from "./components/Hero";
import { Modals } from "./components/Modals";
import { ReadingView } from "./components/ReadingView";
import { TopBar } from "./components/TopBar";
import { EvaluationPage, EvidencePage, HistoryPage, PapersPage, SettingsPage } from "./pages/Pages";
import { AppProvider, useApp } from "./state";

function Dashboard() {
  const { reading } = useApp();
  if (reading) return <ReadingView />;
  return (
    <div className="dash motion-safe:animate-fade-in">
      <Hero />
      <div className="mt-6">
        <AskCard />
      </div>
      {/* Side by side only when the cards have room (container query in index.css). */}
      <div className="dash-grid mt-5 grid grid-cols-1 items-start gap-5">
        <EvidenceCard />
        <div className="grid gap-5">
          <ActivityCard />
          <QuickActions />
          <LocalCard />
        </div>
      </div>
    </div>
  );
}

function Shell() {
  const { page, healthDown, health, reading } = useApp();
  const index = health?.index;
  return (
    <div className="min-h-screen bg-glow">
      <main className={`mx-auto min-w-0 max-w-[1500px] px-6 pt-3 min-[1100px]:px-10 ${reading ? "pb-3" : "pb-10"}`}>
        {/* Reading mode fills the window (its panels scroll on their own), so it keeps a small bottom margin. */}
        <TopBar />
        {healthDown && (
          <div role="alert" className="mt-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">
            Cannot reach the PaperTrail API. Start it with scripts\start.ps1.
          </div>
        )}
        {!healthDown && index?.state === "reindexing" && (
          <div role="status" className="mt-4 rounded-lg bg-unaddressed-bg px-4 py-2 text-sm text-ink">
            The search model changed, so your papers are being re-indexed ({index.total ? `${index.done}/${index.total} done` : "starting"}). Asking
            questions and changing papers will work again when it finishes. This happens once.
          </div>
        )}
        {!healthDown && index?.state === "error" && (
          <div role="alert" className="mt-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">
            Re-indexing for the new search model failed: {index.error}. Restart the API to try again.
          </div>
        )}
        <div className={page === "workspace" ? "" : "mt-6"}>
          {page === "workspace" && <Dashboard />}
          {page === "papers" && <PapersPage />}
          {page === "map" && <EvidencePage />}
          {page === "history" && <HistoryPage />}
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
