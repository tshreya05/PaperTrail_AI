import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, askStream, StoppedError, StreamServerError, type AskStage, type Stoppable } from "./api";
import type { AskResponse, ChatSummary, Doc, EvidenceMap, Health, HistoryTurn, PaperStance, RunSummary, Workspace } from "./types";

export type Page = "workspace" | "papers" | "map" | "history" | "eval" | "settings";
export type Tab = "answer" | "claims" | "map" | "sources";
export type Busy = { kind: "ask" | "map"; question: string; startedAt: number; stage?: AskStage } | null;

/** One question and its answer in the reading view's conversation. */
export interface Turn {
  id: number;
  question: string;
  answer: AskResponse | null; // null while pending or on error
  error: string | null;
  map?: EvidenceMap; // set for an evidence map opened in the reading view
}

/** A stance can be opened in the paper pane when the model judged it from a real deciding passage. */
export const stanceOpenable = (p: PaperStance) =>
  !!p.passage && p.source !== "rule:below_threshold" && p.source !== "rule:no_passages";

/** Which citation the paper pane shows: the turn it belongs to and its index in that answer's citations. */
export interface Focus {
  turnId: number;
  cite: number;
}

const NAME_KEY = "papertrail.displayName";
const WS_KEY = "papertrail.workspace";

interface AppState {
  page: Page;
  setPage: (p: Page) => void;
  tab: Tab;
  setTab: (t: Tab) => void;
  health: Health | null;
  healthDown: boolean;
  workspaces: Workspace[];
  workspace: Workspace | null;
  selectWorkspace: (id: string) => void;
  createWorkspace: (name: string) => Promise<void>;
  docs: Doc[];
  refreshDocs: () => Promise<void>;
  runs: RunSummary[];
  displayName: string;
  setDisplayName: (n: string) => void;
  question: string;
  setQuestion: (q: string) => void;
  busy: Busy;
  elapsed: number;
  error: string | null;
  answer: AskResponse | null;
  evidence: EvidenceMap | null;
  mapFilter: "contradicting" | null;
  /** force: answer even when the best passage is below the relevance threshold (low confidence). */
  runAsk: (q: string, opts?: { force?: boolean }) => Promise<void>;
  /** Reading view: split screen with the cited paper on one side and the conversation on the other. */
  reading: boolean;
  closeReading: () => void;
  openReading: () => void;
  turns: Turn[];
  focus: Focus | null;
  setFocus: (f: Focus) => void;
  /** Open an evidence map's paper in the reading view, its deciding quote highlighted. */
  openStance: (map: EvidenceMap, paperIndex: number) => void;
  runMap: (q: string, opts?: { asClaim?: boolean; filter?: "contradicting" | null; documentIds?: string[] }) => Promise<void>;
  uploadOpen: boolean;
  setUploadOpen: (b: boolean) => void;
  aboutOpen: boolean;
  setAboutOpen: (b: boolean) => void;
  newWorkspaceOpen: boolean;
  setNewWorkspaceOpen: (b: boolean) => void;
  deleteWorkspace: (id: string) => Promise<void>;
  deleteWorkspaceOpen: boolean;
  setDeleteWorkspaceOpen: (b: boolean) => void;
  limitationsOpen: boolean;
  setLimitationsOpen: (b: boolean) => void;
  focusQuestion: () => void;
  registerQuestionInput: (el: HTMLInputElement | null) => void;
  /** Stop the running question or evidence map: the server stops its model call too. */
  stop: () => void;
  /** A stopped question, handed back so the reading view's box can show it for editing. */
  stoppedQuestion: { text: string; at: number } | null;
  /** Saved chats of the current workspace, most recently used first. */
  chats: ChatSummary[];
  /** The saved chat the reading view's conversation belongs to; null until its first answer is saved. */
  chatId: string | null;
  newChat: () => void;
  openChat: (id: string) => Promise<void>;
  deleteChat: (id: string) => Promise<void>;
}

const Ctx = createContext<AppState | null>(null);

const HISTORY_TURNS = 3;

/** The conversation's last answered questions, oldest first, for understanding a follow-up.
 *  Evidence maps and failed questions are left out. */
export function historyFrom(turns: Turn[]): HistoryTurn[] {
  return turns
    .filter((t) => t.answer && !t.map)
    .slice(-HISTORY_TURNS)
    .map((t) => {
      const a = t.answer!;
      const text = a.refused ? `(Not answered: ${a.refusal_reason ?? "the papers do not answer this"})` : a.final_answer;
      return {
        question: a.question,
        answer: text.replace(/\s*\[(\d+|unsupported|contradicted)\]/g, "").trim(),
        papers: [...new Set(a.citations.map((c) => c.document_title))],
      };
    });
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside AppProvider");
  return v;
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [page, setPage] = useState<Page>("workspace");
  const [tab, setTab] = useState<Tab>("answer");
  const [health, setHealth] = useState<Health | null>(null);
  const [healthDown, setHealthDown] = useState(false);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [wsId, setWsId] = useState<string | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [displayName, setNameState] = useState(() => localStorage.getItem(NAME_KEY) || "Researcher");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState<Busy>(null);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [evidence, setEvidence] = useState<EvidenceMap | null>(null);
  const [mapFilter, setMapFilter] = useState<"contradicting" | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [limitationsOpen, setLimitationsOpen] = useState(false);
  const [newWorkspaceOpen, setNewWorkspaceOpen] = useState(false);
  const [deleteWorkspaceOpen, setDeleteWorkspaceOpen] = useState(false);
  const [reading, setReading] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const turnsRef = useRef<Turn[]>([]);
  turnsRef.current = turns;
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const running = useRef<{ requestId: string; ctrl: AbortController } | null>(null);
  const [stoppedQuestion, setStoppedQuestion] = useState<{ text: string; at: number } | null>(null);

  /** A stoppable request: an id the server knows it by, and an abort signal for this page. */
  const startRequest = (): Stoppable => {
    const ctrl = new AbortController();
    const requestId = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    running.current = { requestId, ctrl };
    return { requestId, signal: ctrl.signal };
  };
  const stop = useCallback(() => {
    const r = running.current;
    if (!r) return;
    void api.cancelRequest(r.requestId).catch(() => {}); // the server stops the model; ignore if it already finished
    r.ctrl.abort();
  }, []);
  const [chatId, setChatId] = useState<string | null>(null);
  const chatIdRef = useRef<string | null>(null);
  chatIdRef.current = chatId;
  const [focus, setFocus] = useState<Focus | null>(null);
  const turnSeq = useRef(0);
  const questionInput = useRef<HTMLInputElement | null>(null);

  const workspace = useMemo(() => workspaces.find((w) => w.id === wsId) ?? null, [workspaces, wsId]);

  // Health: polled so the status dot reflects reality. A paper count change polls at once,
  // so background reading of a new upload's details shows up straight away.
  const [healthKick, setHealthKick] = useState(0);
  const docCount = useRef(-1);
  useEffect(() => {
    let live = true;
    let t: ReturnType<typeof setTimeout>;
    // Every 30 s; every 5 s while papers are being re-indexed or read in the background, so the progress moves.
    const tick = () =>
      api
        .health()
        .then((h) => {
          if (!live) return;
          setHealth(h);
          setHealthDown(false);
          const moving = h.index?.state === "reindexing" || h.details?.state === "waiting" || h.details?.state === "reading";
          t = setTimeout(tick, moving ? 5000 : 30000);
        })
        .catch(() => {
          if (!live) return;
          setHealthDown(true);
          t = setTimeout(tick, 30000);
        });
    tick();
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [healthKick]);

  // Workspaces
  useEffect(() => {
    api
      .workspaces()
      .then((list) => {
        setWorkspaces(list);
        const saved = localStorage.getItem(WS_KEY);
        setWsId((cur) => cur ?? (list.find((w) => w.id === saved) ?? list[0])?.id ?? null);
      })
      .catch((e: ApiError) => setError(e.message));
  }, []);

  const refreshDocs = useCallback(async () => {
    if (!wsId) return setDocs([]);
    try {
      const next = await api.documents(wsId);
      if (next.length !== docCount.current) setHealthKick((k) => k + 1);
      docCount.current = next.length;
      setDocs(next);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [wsId]);

  const refreshRuns = useCallback(async () => {
    if (!wsId) return setRuns([]);
    try {
      setRuns(await api.runs(wsId, 200));
    } catch {
      setRuns([]);
    }
  }, [wsId]);

  const refreshChats = useCallback(async () => {
    if (!wsId) return setChats([]);
    try {
      setChats(await api.conversations(wsId));
    } catch {
      setChats([]);
    }
  }, [wsId]);

  /** Save an answered turn to the current chat, starting a chat with the first one. A failed save
   *  does not touch the answer on screen: the chat just misses that turn. */
  const saveTurn = useCallback(
    async (question: string, kind: "answer" | "map", data: unknown) => {
      if (!wsId) return;
      try {
        const current = chatIdRef.current;
        if (current) await api.addConversationTurn(current, question, kind, data);
        else {
          const created = await api.createConversation(wsId, question, kind, data);
          chatIdRef.current = created.id;
          setChatId(created.id);
        }
        void refreshChats();
      } catch (e) {
        console.warn("Could not save this question to the chat history:", e);
      }
    },
    [wsId, refreshChats],
  );

  useEffect(() => {
    setAnswer(null);
    setEvidence(null);
    setError(null);
    setTurns([]);
    setFocus(null);
    setReading(false);
    setChatId(null);
    chatIdRef.current = null;
    void refreshDocs();
    void refreshRuns();
    void refreshChats();
  }, [wsId, refreshDocs, refreshRuns, refreshChats]);

  // Elapsed-time counter while a request runs.
  useEffect(() => {
    if (!busy) return setElapsed(0);
    const t = setInterval(() => setElapsed(Math.floor((Date.now() - busy.startedAt) / 1000)), 1000);
    return () => clearInterval(t);
  }, [busy]);

  const selectWorkspace = useCallback((id: string) => {
    localStorage.setItem(WS_KEY, id);
    setWsId(id);
  }, []);

  const createWorkspace = useCallback(
    async (name: string) => {
      const ws = await api.createWorkspace(name);
      setWorkspaces((l) => [...l, ws]);
      selectWorkspace(ws.id);
    },
    [selectWorkspace],
  );

  /** Delete a workspace on the server, then drop it here and switch to another one (or none). */
  const deleteWorkspace = useCallback(
    async (id: string) => {
      await api.deleteWorkspace(id);
      const rest = workspaces.filter((w) => w.id !== id);
      setWorkspaces(rest);
      if (localStorage.getItem(WS_KEY) === id) localStorage.removeItem(WS_KEY);
      if (wsId === id) {
        if (rest[0]) selectWorkspace(rest[0].id);
        else setWsId(null);
      }
    },
    [workspaces, wsId, selectWorkspace],
  );

  const runAsk = useCallback(
    async (q: string, opts: { force?: boolean } = {}) => {
      if (!wsId || busy || !q.trim()) return;
      const id = ++turnSeq.current;
      // "Answer anyway" re-asks a question that was already rewritten: no conversation needed.
      const history = opts.force ? undefined : historyFrom(turnsRef.current);
      setError(null);
      setTurns((t) => [...t, { id, question: q.trim(), answer: null, error: null }]);
      setReading(true);
      setBusy({ kind: "ask", question: q, startedAt: Date.now() });
      const stoppable = startRequest();
      try {
        let a: AskResponse;
        if (opts.force) {
          // "Answer anyway": the streaming endpoint has no force option, so use /ask (no stages).
          a = await api.ask(wsId, q.trim(), true, history, stoppable);
        } else {
          try {
            a = await askStream(wsId, q.trim(), (stage) => setBusy((b) => (b ? { ...b, stage } : b)), history, stoppable);
          } catch (e) {
            if (e instanceof StreamServerError || e instanceof StoppedError) throw e; // /ask would end the same way
            setBusy((b) => (b ? { ...b, stage: undefined } : b)); // streaming failed: fall back, without stages
            a = await api.ask(wsId, q.trim(), false, history, stoppable);
          }
        }
        setAnswer(a);
        setTab("answer");
        setTurns((t) => t.map((x) => (x.id === id ? { ...x, answer: a } : x)));
        if (!a.refused && a.citations.length > 0) setFocus({ turnId: id, cite: 0 });
        void refreshRuns();
        void saveTurn(q.trim(), "answer", a);
      } catch (e) {
        if (e instanceof StoppedError) {
          // Stopped: the question leaves the conversation and goes back in the box, to edit or drop.
          const others = turnsRef.current.filter((x) => x.id !== id);
          setTurns(others);
          setQuestion(q);
          if (others.length === 0) setReading(false); // nothing else to read: back to the Ask box
          else setStoppedQuestion({ text: q, at: Date.now() });
          return;
        }
        const msg = (e as Error).message;
        setError(msg);
        setTurns((t) => t.map((x) => (x.id === id ? { ...x, error: msg } : x)));
      } finally {
        running.current = null;
        setBusy(null);
      }
    },
    [wsId, busy, refreshRuns, saveTurn],
  );

  const newChat = useCallback(() => {
    setTurns([]);
    setFocus(null);
    setAnswer(null);
    setError(null);
    setChatId(null);
    chatIdRef.current = null;
  }, []);

  const openChat = useCallback(
    async (id: string) => {
      if (busy) return;
      try {
        const chat = await api.conversation(id);
        const restored: Turn[] = chat.turns.map((t) =>
          t.kind === "map"
            ? { id: ++turnSeq.current, question: t.question, answer: null, error: null, map: t.data as EvidenceMap }
            : { id: ++turnSeq.current, question: t.question, answer: t.data as AskResponse, error: null },
        );
        setTurns(restored);
        setChatId(chat.id);
        chatIdRef.current = chat.id;
        const last = [...restored].reverse().find((t) => t.answer);
        setAnswer(last?.answer ?? null);
        setFocus(last && last.answer && !last.answer.refused && last.answer.citations.length > 0 ? { turnId: last.id, cite: 0 } : null);
        setError(null);
        setPage("workspace");
        setReading(true);
      } catch (e) {
        setError(`Could not open this chat: ${(e as Error).message}`);
      }
    },
    [busy],
  );

  const deleteChat = useCallback(
    async (id: string) => {
      await api.deleteConversation(id);
      if (chatIdRef.current === id) newChat();
      await refreshChats();
    },
    [newChat, refreshChats],
  );

  const runMap = useCallback(
    async (q: string, opts: { asClaim?: boolean; filter?: "contradicting" | null; documentIds?: string[] } = {}) => {
      if (!wsId || busy || !q.trim()) return;
      setError(null);
      setBusy({ kind: "map", question: q, startedAt: Date.now() });
      const stoppable = startRequest();
      try {
        const m = await api.evidenceMap(wsId, q.trim(), opts.documentIds, stoppable);
        setEvidence({ ...m, asClaim: opts.asClaim });
        setMapFilter(opts.filter ?? null);
        setTab("map");
        void refreshRuns();
      } catch (e) {
        if (!(e instanceof StoppedError)) setError((e as Error).message);
      } finally {
        running.current = null;
        setBusy(null);
      }
    },
    [wsId, busy, refreshRuns],
  );

  const value: AppState = {
    page,
    setPage,
    tab,
    setTab,
    health,
    healthDown,
    workspaces,
    workspace,
    selectWorkspace,
    createWorkspace,
    docs,
    refreshDocs,
    runs,
    displayName,
    setDisplayName: (n) => {
      const v = n.trim() || "Researcher";
      localStorage.setItem(NAME_KEY, v);
      setNameState(v);
    },
    question,
    setQuestion,
    busy,
    elapsed,
    error,
    answer,
    evidence,
    mapFilter,
    runAsk,
    reading,
    closeReading: () => setReading(false),
    openReading: () => setReading(true),
    turns,
    focus,
    setFocus,
    openStance: (map, paperIndex) => {
      const existing = turns.find((t) => t.map === map);
      const id = existing?.id ?? ++turnSeq.current;
      if (!existing) {
        setTurns((t) => [...t, { id, question: map.question, answer: null, error: null, map }]);
        void saveTurn(map.question, "map", map);
      }
      setFocus({ turnId: id, cite: paperIndex });
      setPage("workspace");
      setReading(true);
    },
    runMap,
    uploadOpen,
    setUploadOpen,
    aboutOpen,
    setAboutOpen,
    newWorkspaceOpen,
    setNewWorkspaceOpen,
    deleteWorkspace,
    deleteWorkspaceOpen,
    setDeleteWorkspaceOpen,
    limitationsOpen,
    setLimitationsOpen,
    stop,
    stoppedQuestion,
    chats,
    chatId,
    newChat,
    openChat,
    deleteChat,
    focusQuestion: () => questionInput.current?.focus(),
    registerQuestionInput: (el) => {
      questionInput.current = el;
    },
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
