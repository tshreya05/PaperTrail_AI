import { BookOpen, FileText, Home, Info, Network, Plus, Scale, Settings, Trash2 } from "lucide-react";
import { useApp, type Page } from "../state";
import { Dropdown, PdfIcon } from "../ui";

const NAV: { page: Page; label: string; icon: typeof Home }[] = [
  { page: "workspace", label: "Workspace", icon: Home },
  { page: "papers", label: "My Papers", icon: FileText },
  { page: "map", label: "Evidence Map", icon: Network },
  { page: "eval", label: "Evaluation", icon: Scale },
  { page: "settings", label: "Settings", icon: Settings },
];

export function Avatar({ name, size = 40 }: { name: string; size?: number }) {
  return (
    <span
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-full bg-primary font-semibold text-white"
      style={{ width: size, height: size, fontSize: size * 0.4 }}
    >
      {(name.trim()[0] ?? "R").toUpperCase()}
    </span>
  );
}

export function Sidebar() {
  const app = useApp();
  const shown = app.docs.slice(0, 3);

  return (
    <aside
      aria-label="Sidebar"
      className="sidebar-scroll flex h-screen w-[72px] shrink-0 flex-col overflow-y-auto px-3 py-5 text-white min-[900px]:w-[244px] min-[900px]:px-4"
      style={{ background: "linear-gradient(180deg, #2A1766 0%, #4A2A9E 100%)" }}
    >
      <div className="mb-6 flex items-center gap-3 px-1 min-[900px]:px-2">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-violet-400 to-primary">
          <BookOpen size={24} />
        </span>
        <div className="hidden min-[900px]:block">
          <div className="text-[22px] font-bold leading-6">PaperTrail</div>
          <div className="text-[13px] text-white/70">Research Assistant</div>
        </div>
      </div>

      <nav aria-label="Main" className="flex flex-col gap-1">
        {NAV.map(({ page, label, icon: Icon }) => {
          const active = app.page === page;
          return (
            <button
              key={page}
              type="button"
              aria-current={active ? "page" : undefined}
              aria-label={label}
              title={label}
              onClick={() => app.setPage(page)}
              className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-[15px] [@media(max-height:659px)]:py-2 transition min-[900px]:px-4 ${
                active ? "bg-white/[0.14] font-semibold" : "text-white/85 hover:bg-white/10"
              } justify-center min-[900px]:justify-start`}
            >
              <Icon size={20} />
              <span className="hidden min-[900px]:inline">{label}</span>
            </button>
          );
        })}
      </nav>

      <div className="mt-5 hidden border-t border-white/15 pt-4 min-[900px]:block">
        <div className="mb-2 text-[13px] text-white/70">Current Workspace</div>
        <Dropdown
          label="Current workspace"
          buttonClass="flex w-full items-center gap-3 rounded-xl bg-white/[0.12] px-3 py-2.5 text-left text-sm"
          button={
            <>
              <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-violet-400" />
              <span className="flex-1 leading-tight">{app.workspace?.name ?? "No workspace"}</span>
              <span aria-hidden>⌄</span>
            </>
          }
          items={[
            ...app.workspaces.map((w) => ({
              key: w.id,
              label: w.name,
              selected: w.id === app.workspace?.id,
              onSelect: () => app.selectWorkspace(w.id),
            })),
            { key: "__new", label: <span className="flex items-center gap-2 text-primary"><Plus size={14} /> New workspace</span>, onSelect: () => app.setNewWorkspaceOpen(true) },
            ...(app.workspace
              ? [{ key: "__delete", label: <span className="flex items-center gap-2 text-red-700"><Trash2 size={14} /> Delete this workspace…</span>, onSelect: () => app.setDeleteWorkspaceOpen(true) }]
              : []),
          ]}
        />
      </div>

      <div className="mt-5 hidden min-[900px]:block">
        <div className="mb-3 text-[15px] font-semibold">Uploaded Papers ({app.docs.length})</div>
        {/* On short windows the list gives way to "View all", so the sidebar fits without scrolling. */}
        <ul className="flex flex-col gap-3 [@media(max-height:719px)]:hidden">
          {shown.map((d) => (
            <li key={d.id} className="flex items-start gap-3">
              <PdfIcon />
              <div className="min-w-0 text-[13px] leading-snug">
                <div className="line-clamp-2 break-words">{d.title || d.filename}</div>
                <div className="text-white/60">({d.n_pages} pages)</div>
              </div>
            </li>
          ))}
          {app.docs.length === 0 && <li className="text-[13px] text-white/60">No papers yet.</li>}
        </ul>
        {app.docs.length > 0 && (
          <button
            onClick={() => app.setPage("papers")}
            className="text-[13px] font-medium text-violet-200 underline-offset-2 hover:underline [@media(min-height:720px)]:hidden"
          >
            View papers
          </button>
        )}
        {app.docs.length > 3 && (
          <button onClick={() => app.setPage("papers")} className="mt-3 text-[13px] font-medium text-violet-200 underline-offset-2 hover:underline [@media(max-height:719px)]:hidden">
            View all
          </button>
        )}
      </div>

      <div className="mt-auto hidden pt-5 min-[900px]:[@media(min-height:860px)]:block">
        <div className="rounded-2xl bg-white/[0.1] p-4">
          <div className="mb-1 flex items-center gap-2 text-[15px] font-semibold">
            <Info size={16} /> How it works
          </div>
          <p className="mb-3 text-[13px] leading-snug text-white/75">
            Runs locally on your computer. Answers take a few minutes. Text PDFs only.
          </p>
          <button type="button" onClick={() => app.setAboutOpen(true)} className="w-full rounded-xl bg-primary px-3 py-2.5 text-sm font-semibold hover:bg-primary-dark">
            Learn more
          </button>
        </div>
      </div>

      {/* Short windows: the same entry point as one line, so the sidebar needs no scroll bar. */}
      <div className="mt-auto hidden pt-4 min-[900px]:block min-[900px]:[@media(min-height:860px)]:hidden">
        <button
          type="button"
          onClick={() => app.setAboutOpen(true)}
          className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-[13px] text-white/80 hover:bg-white/10"
        >
          <Info size={16} /> How it works · runs locally
        </button>
      </div>

      <button
        type="button"
        aria-label="New workspace"
        title="New workspace"
        onClick={() => app.setNewWorkspaceOpen(true)}
        className="mx-auto mt-4 rounded-xl bg-white/[0.12] p-3 hover:bg-white/20 min-[900px]:hidden"
      >
        <Plus size={20} />
      </button>

      <div className="mt-4 flex items-center gap-3 border-t border-white/15 pt-4 max-[899px]:mt-auto max-[899px]:justify-center">
        <Avatar name={app.displayName} size={40} />
        <div className="hidden min-w-0 flex-1 min-[900px]:block">
          <div className="truncate text-sm font-semibold">{app.displayName}</div>
          <div className="truncate text-xs text-white/65">{app.workspace?.name ?? "Local session"}</div>
        </div>
        <button
          type="button"
          aria-label="Settings"
          title="Settings"
          onClick={() => app.setPage("settings")}
          className="hidden rounded-lg p-2 text-white/80 hover:bg-white/10 min-[900px]:block"
        >
          <Settings size={18} />
        </button>
      </div>
    </aside>
  );
}
