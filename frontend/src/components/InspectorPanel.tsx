import React, { useEffect, useRef, useState } from "react";
import { Brain, CheckCircle2, ChevronDown, ChevronRight, CircleDot, Loader2, Terminal, X, XCircle } from "lucide-react";

export interface ReasoningToolStep {
  id: string;
  name: string;
  arguments: string;
  startedAt?: number;
  durationMs?: number;
  ok?: boolean;
  output?: unknown;
  liveOutput?: string;
  status: "running" | "done" | "error";
}

function stripAnsi(text: string): string {
  // Remove códigos de cor/cursor ANSI (\u001b[...m, etc.)
  return text.replace(/\x1b\[[0-9;]*[a-zA-Z]/g, "").replace(/\u001b\[[0-9;]*[a-zA-Z]/g, "");
}

function parseToolArgs(raw: string): Record<string, any> | null {
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

interface Props {
  open: boolean;
  onClose: () => void;
  reasoningSteps: ReasoningToolStep[];
  activeSkillsUsed: string[];
  isThinking: boolean;
  elapsedMs: number;
  nowMs: number;
  hasResponse: boolean;
}

function fmtDur(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  if (s < 60) return `${s}s`;
  return `${Math.floor(s / 60)}m ${s % 60}s`;
}

export const InspectorPanel: React.FC<Props> = ({
  open,
  onClose,
  reasoningSteps,
  activeSkillsUsed,
  isThinking,
  elapsedMs,
  nowMs,
  hasResponse,
}) => {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [panelWidth, setPanelWidth] = useState<number>(() => {
    if (typeof window === "undefined") return 380;
    const saved = Number(localStorage.getItem("nexus_inspector_width"));
    return Number.isFinite(saved) && saved >= 280 && saved <= 760 ? saved : 380;
  });
  const draggingRef = useRef(false);

  useEffect(() => {
    const onMouseMove = (e: MouseEvent) => {
      if (!draggingRef.current) return;
      const next = Math.max(280, Math.min(760, window.innerWidth - e.clientX));
      setPanelWidth(next);
    };
    const onMouseUp = () => {
      if (!draggingRef.current) return;
      draggingRef.current = false;
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    };
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);
    return () => {
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
    };
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem("nexus_inspector_width", String(panelWidth));
    } catch {}
  }, [panelWidth]);

  if (!open) return null;

  const hasAnyRunning = reasoningSteps.some((s) => s.status === "running");
  const showTimeline = isThinking || reasoningSteps.length > 0 || activeSkillsUsed.length > 0 || hasResponse;

  return (
    <aside
      style={{ ["--inspector-w" as any]: `${panelWidth}px` }}
      className="fixed inset-y-0 right-0 z-40 flex h-full w-full max-w-sm shrink-0 flex-col border-l border-white/10 bg-[#171717] p-4 shadow-2xl md:relative md:max-w-none md:w-[var(--inspector-w)] md:shadow-none"
    >
      <div
        onMouseDown={(e) => {
          e.preventDefault();
          draggingRef.current = true;
          document.body.style.cursor = "col-resize";
          document.body.style.userSelect = "none";
        }}
        title="Arraste para redimensionar"
        className="absolute inset-y-0 left-0 z-50 hidden w-1.5 cursor-col-resize transition hover:bg-emerald-500/40 active:bg-emerald-500/70 md:block"
      />
      <div className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Brain className={`h-4 w-4 text-emerald-400 ${isThinking ? "animate-pulse" : ""}`} />
          <span className="text-sm font-semibold text-zinc-100">Raciocínio</span>
          {isThinking && (
            <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10.5px] font-medium text-emerald-400">
              {fmtDur(elapsedMs)}
            </span>
          )}
        </div>
        <button
          onClick={onClose}
          className="rounded-lg p-1 text-zinc-400 transition hover:bg-white/10 hover:text-white"
          title="Fechar painel"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto pr-1 text-xs">
        {!showTimeline ? (
          <div className="rounded-xl border border-white/10 bg-[#121212] p-3 text-[11.5px] text-zinc-500">
            Envie uma mensagem para acompanhar a árvore cronológica de raciocínio e execução do assistente.
          </div>
        ) : (
          <div className="relative ml-2 space-y-4 border-l border-white/15 pl-4">
            {/* Ponto A: Início */}
            <div className="relative">
              <span className="absolute -left-[23px] top-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-[#171717]">
                <CircleDot className="h-3.5 w-3.5 text-blue-400" />
              </span>
              <div className="font-medium text-zinc-200">Início da análise</div>
              <div className="mt-0.5 text-[11px] text-zinc-500">
                Solicitação interpretada e contexto preparado.
              </div>
              {activeSkillsUsed.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {activeSkillsUsed.map((sk) => (
                    <span
                      key={sk}
                      className="rounded-md bg-amber-500/15 px-1.5 py-0.5 text-[10.5px] text-amber-300"
                    >
                      {sk}
                    </span>
                  ))}
                </div>
              )}
            </div>

            {/* Etapas intermediárias: Tools */}
            {reasoningSteps.map((step, idx) => {
              const isTerminalTool = step.name === "execute_powershell" || step.name === "execute_python";
              const exp =
                expandedIds[step.id] !== undefined
                  ? expandedIds[step.id]
                  : step.status === "running" && isTerminalTool;
              const dur =
                typeof step.durationMs === "number"
                  ? step.durationMs
                  : step.status === "running" && step.startedAt
                  ? Math.max(0, nowMs - step.startedAt)
                  : 0;
              return (
                <div key={step.id} className="relative">
                  <span className="absolute -left-[23px] top-1 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-[#171717]">
                    {step.status === "running" ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-400" />
                    ) : step.status === "error" ? (
                      <XCircle className="h-3.5 w-3.5 text-red-400" />
                    ) : (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                    )}
                  </span>
                  <div className="overflow-hidden rounded-lg border border-white/10 bg-[#121212]">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedIds((prev) => ({ ...prev, [step.id]: !prev[step.id] }))
                      }
                      className="flex w-full items-center justify-between px-2.5 py-2 text-left transition hover:bg-white/5"
                    >
                      <div className="min-w-0 pr-2">
                        <div className="text-[10px] uppercase tracking-wider text-zinc-500">
                          Etapa {idx + 1}
                        </div>
                        <div className="truncate font-mono text-[11.5px] font-medium text-zinc-200">
                          {step.name}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1 text-[10.5px] text-zinc-400">
                        <span>{fmtDur(dur)}</span>
                        {exp ? (
                          <ChevronDown className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5" />
                        )}
                      </div>
                    </button>
                    {exp && (
                      (() => {
                        const outObj =
                          step.output && typeof step.output === "object"
                            ? (step.output as Record<string, any>)
                            : null;
                        const diffText = typeof outObj?.diff === "string" ? outObj.diff : "";
                        if (diffText) {
                          return (
                            <div className="border-t border-white/10 bg-black/40">
                              <div className="flex items-center justify-between border-b border-white/10 px-2.5 py-1 text-[10.5px]">
                                <span className="truncate font-mono text-zinc-300">
                                  {outObj?.path || step.name}
                                </span>
                                <span
                                  className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                    outObj?.action === "created"
                                      ? "bg-emerald-500/15 text-emerald-400"
                                      : "bg-amber-500/15 text-amber-300"
                                  }`}
                                >
                                  {outObj?.action === "created" ? "Criado" : "Alterado"}
                                </span>
                              </div>
                              <pre className="max-h-56 overflow-auto p-1.5 font-mono text-[10.5px] leading-4">
                                {diffText.split("\n").map((line, lIdx) => {
                                  const cls = line.startsWith("@@")
                                    ? "bg-sky-500/10 text-sky-400"
                                    : line.startsWith("+") && !line.startsWith("+++")
                                    ? "bg-emerald-500/15 text-emerald-300"
                                    : line.startsWith("-") && !line.startsWith("---")
                                    ? "bg-red-500/15 text-red-300"
                                    : "text-zinc-400";
                                  return (
                                    <div key={lIdx} className={`whitespace-pre-wrap px-1.5 ${cls}`}>
                                      {line || " "}
                                    </div>
                                  );
                                })}
                              </pre>
                            </div>
                          );
                        }
                        if (isTerminalTool) {
                          const parsedArgs = parseToolArgs(step.arguments);
                          const cmdText =
                            step.name === "execute_powershell"
                              ? String(parsedArgs?.command || step.arguments)
                              : String(parsedArgs?.code || step.arguments);
                          const stdoutText = stripAnsi(
                            typeof outObj?.stdout === "string"
                              ? outObj.stdout
                              : step.liveOutput || ""
                          );
                          const stderrText = stripAnsi(
                            typeof outObj?.stderr === "string" ? outObj.stderr : ""
                          );
                          const exitCode = typeof outObj?.exit_code === "number" ? outObj.exit_code : null;
                          return (
                            <div className="border-t border-white/10 bg-[#0b0b0b]">
                              <div className="flex items-center justify-between border-b border-white/[0.07] bg-white/[0.02] px-2.5 py-1.5 text-[10.5px]">
                                <span className="inline-flex items-center gap-1.5 font-mono text-zinc-300">
                                  <Terminal className="h-3 w-3 text-emerald-400" />
                                  <span>{step.name === "execute_powershell" ? "PowerShell" : "Python"}</span>
                                </span>
                                {step.status === "running" ? (
                                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
                                    Em execução
                                  </span>
                                ) : exitCode !== null ? (
                                  <span
                                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-medium ${
                                      exitCode === 0
                                        ? "bg-emerald-500/15 text-emerald-400"
                                        : "bg-red-500/15 text-red-400"
                                    }`}
                                  >
                                    exit {exitCode}
                                  </span>
                                ) : null}
                              </div>
                              <pre className="max-h-24 overflow-auto border-b border-white/[0.06] bg-black/50 px-2.5 py-1.5 font-mono text-[10.5px] leading-4 whitespace-pre-wrap text-emerald-300/95">
                                {`$ ${cmdText}`}
                              </pre>
                              {(stdoutText || stderrText || step.status === "running") && (
                                <pre className="max-h-52 overflow-auto p-2.5 font-mono text-[10.5px] leading-4 whitespace-pre-wrap text-zinc-300">
                                  {stdoutText ? <span>{stdoutText}</span> : null}
                                  {stderrText ? (
                                    <span className="block text-red-300/90">
                                      {stdoutText ? `\n${stderrText}` : stderrText}
                                    </span>
                                  ) : null}
                                  {!stdoutText && !stderrText && step.status === "running" && (
                                    <span className="text-zinc-500">Aguardando saída do processo...</span>
                                  )}
                                </pre>
                              )}
                            </div>
                          );
                        }
                        return (
                          <pre className="max-h-44 overflow-auto whitespace-pre-wrap border-t border-white/10 bg-black/40 p-2 font-mono text-[10.5px] text-zinc-300">
                            {stripAnsi(
                              `Args: ${step.arguments}\n\nResultado: ${
                                step.output !== undefined
                                  ? JSON.stringify(step.output, null, 2)
                                  : "..."
                              }`
                            )}
                          </pre>
                        );
                      })()
                    )}
                  </div>
                </div>
              );
            })}

            {/* Pensamento em andamento antes da resposta final */}
            {isThinking && !hasAnyRunning && (
              <div className="relative">
                <span className="absolute -left-[23px] top-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-[#171717]">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-400" />
                </span>
                <div className="font-medium text-zinc-300">
                  {reasoningSteps.length > 0
                    ? "Avaliando resultados e formulando resposta..."
                    : "Pensando e planejando resposta..."}
                </div>
              </div>
            )}

            {/* Ponto Final */}
            {!isThinking && (hasResponse || reasoningSteps.length > 0) && (
              <div className="relative">
                <span className="absolute -left-[23px] top-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-[#171717]">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                </span>
                <div className="font-medium text-emerald-400">Conclusão</div>
                <div className="mt-0.5 text-[11px] text-zinc-500">
                  Resposta final entregue ao usuário.
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
};
