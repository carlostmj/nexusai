import React, { useState } from "react";
import { useEffect } from "react";
import { Check, Code2, Copy, Eye, Maximize2, Minimize2, Wrench } from "lucide-react";
import { AudioPlayer } from "./AudioPlayer";
import { Model3DPreview } from "./Model3DPreview";

const MathExpression: React.FC<{
  expr: string;
  displayMode: boolean;
  className?: string;
}> = ({ expr, displayMode, className }) => {
  const [html, setHtml] = useState(expr);

  useEffect(() => {
    let current = true;
    Promise.all([import("katex"), import("katex/dist/katex.min.css")])
      .then(([{ default: katex }]) => {
        let rendered = expr;
        try {
          rendered = katex.renderToString(expr.replace(/\\\$/g, "\\$").trim(), {
            displayMode,
            throwOnError: false,
            strict: false,
          });
        } catch {
          // Keep the source visible if KaTeX cannot parse a partial expression.
        }
        if (current) setHtml(rendered);
      })
      .catch(() => {
        if (current) setHtml(expr);
      });
    return () => { current = false; };
  }, [expr, displayMode]);

  if (displayMode) {
    return <div className={className} dangerouslySetInnerHTML={{ __html: html }} />;
  }
  return <span className={className} dangerouslySetInnerHTML={{ __html: html }} />;
};

function renderInline(text: string): React.ReactNode[] {
  const tokens: React.ReactNode[] = [];
  const regex = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)(?:[^$\n]*?\S)?\$|!\[[^\]]*\]\((?:https?:\/\/|\/)[^\s)]+\)|\[[^\]]+\]\((?:https?:\/\/|\/)[^\s)]+\))/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > last) {
      tokens.push(text.slice(last, match.index).replace(/\\\$/g, "$"));
    }
    const raw = match[0];
    if (raw.startsWith("\\(") && raw.endsWith("\\)")) {
      const expr = raw.slice(2, -2);
      tokens.push(
        <MathExpression
          key={key++}
          expr={expr}
          displayMode={false}
          className="inline-block align-middle"
        />
      );
    } else if (raw.startsWith("$") && raw.endsWith("$") && raw.length >= 2) {
      const expr = raw.slice(1, -1);
      tokens.push(
        <MathExpression
          key={key++}
          expr={expr}
          displayMode={false}
          className="inline-block align-middle"
        />
      );
    } else if (raw.startsWith("![")) {
      const im = raw.match(/^!\[([^\]]*)\]\(((?:https?:\/\/|\/)[^\s)]+)\)$/);
      if (im) {
        tokens.push(
          <a key={key++} href={im[2]} target="_blank" rel="noopener noreferrer" className="my-2 block max-w-md overflow-hidden rounded-xl border border-white/10">
            <img src={im[2]} alt={im[1] || "Imagem gerada"} className="max-h-96 w-full object-contain bg-black/40" />
          </a>
        );
      } else {
        tokens.push(raw);
      }
    } else if (raw.startsWith("**") && raw.endsWith("**")) {
      tokens.push(<strong key={key++} className="font-semibold text-white">{raw.slice(2, -2)}</strong>);
    } else if (raw.startsWith("*") && raw.endsWith("*")) {
      tokens.push(<em key={key++} className="italic text-zinc-200">{raw.slice(1, -1)}</em>);
    } else if (raw.startsWith("`") && raw.endsWith("`")) {
      tokens.push(
        <code key={key++} className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-[12.5px] text-emerald-300">
          {raw.slice(1, -1)}
        </code>
      );
    } else if (raw.startsWith("[")) {
      const m = raw.match(/^\[([^\]]+)\]\(((?:https?:\/\/|\/)[^\s)]+)\)$/);
      if (m) {
        const href = m[2];
        if (/\.(wav|mp3|ogg|m4a)(?:\?|$)/i.test(href)) {
          tokens.push(<AudioPlayer key={key++} src={href} label={m[1]} />);
        } else if (/\.(mp4|webm|mov)(?:\?|$)/i.test(href)) {
          tokens.push(
            <div key={key++} className="my-2 overflow-hidden rounded-xl border border-white/10 bg-black">
              <video controls src={href} className="max-h-96 w-full" />
            </div>
          );
        } else if (/\.(obj|glb|gltf|stl)(?:\?|$)/i.test(href)) {
          tokens.push(<Model3DPreview key={key++} url={href} label={m[1]} />);
        } else {
          tokens.push(
            <a
              key={key++}
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="text-sky-400 underline decoration-sky-400/40 hover:text-sky-300"
            >
              {m[1]}
            </a>
          );
        }
      } else {
        tokens.push(raw);
      }
    }
    last = regex.lastIndex;
  }
  if (last < text.length) {
    tokens.push(text.slice(last).replace(/\\\$/g, "$"));
  }
  return tokens;
}

function highlightCodeLine(line: string): React.ReactNode[] {
  const regex = /(#.*$|\/\/.*$|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:def|class|return|import|from|as|if|elif|else|for|while|try|except|with|async|await|const|let|var|function|export|default|interface|type|true|false|null|None|True|False)\b|\b\d+(?:\.\d+)?\b)/g;
  const parts: React.ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;

  while ((m = regex.exec(line)) !== null) {
    if (m.index > last) parts.push(line.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("#") || tok.startsWith("//")) {
      parts.push(<span key={k++} className="text-zinc-500 italic">{tok}</span>);
    } else if (tok.startsWith('"') || tok.startsWith("'")) {
      parts.push(<span key={k++} className="text-amber-300">{tok}</span>);
    } else if (/^\d/.test(tok)) {
      parts.push(<span key={k++} className="text-emerald-300">{tok}</span>);
    } else {
      parts.push(<span key={k++} className="text-sky-400">{tok}</span>);
    }
    last = regex.lastIndex;
  }
  if (last < line.length) parts.push(line.slice(last));
  return parts.length ? parts : [line];
}

function CodeBlock({ lang, filename, code }: { lang: string; filename?: string; code: string }) {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const normLang = (lang || "").toLowerCase();
  const canPreview = normLang === "html" || normLang === "svg";
  const isVisualHtml =
    normLang === "svg" ||
    (normLang === "html" && /<(?:style|svg|canvas)\b/i.test(code) && !/\bfetch\s*\(/i.test(code));
  const [tab, setTab] = useState<"code" | "preview">(isVisualHtml ? "preview" : "code");

  const handleCopy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const baseStyle =
    "<style>body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:16px;margin:0;color:#18181b;line-height:1.5;}</style>";
  const srcDoc =
    normLang === "svg"
      ? `<!doctype html><html><body style="margin:0;background:#ffffff;display:flex;align-items:center;justify-content:center;min-height:100vh;">${code}</body></html>`
      : /<style\b/i.test(code)
      ? code
      : `<!doctype html><html><head>${baseStyle}</head><body>${code}</body></html>`;

  return (
    <div className="my-2.5 overflow-hidden rounded-xl border border-white/10 bg-[#0c0c0c]">
      <div className="flex items-center justify-between border-b border-white/10 bg-[#151515] px-3 py-1.5 text-xs text-slate-300">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[11px] tracking-wider text-slate-300">
            {filename ? filename : (lang || "código").toUpperCase()}
          </span>
          {canPreview && (
            <div className="ml-2 flex rounded-lg border border-white/15 bg-black/30 p-0.5">
              <button
                type="button"
                onClick={() => setTab("preview")}
                className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] transition ${
                  tab === "preview" ? "bg-blue-600 !text-white" : "text-slate-300 hover:text-slate-100"
                }`}
              >
                <Eye className="h-3 w-3" />
                <span>Preview</span>
              </button>
              <button
                type="button"
                onClick={() => setTab("code")}
                className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] transition ${
                  tab === "code" ? "bg-blue-600 !text-white" : "text-slate-300 hover:text-slate-100"
                }`}
              >
                <Code2 className="h-3 w-3" />
                <span>Código</span>
              </button>
            </div>
          )}
        </div>
        <div className="flex items-center gap-2.5">
          {canPreview && tab === "preview" && (
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              className="inline-flex items-center gap-1 text-slate-300 hover:text-slate-100"
              title={expanded ? "Reduzir preview" : "Expandir preview"}
            >
              {expanded ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            </button>
          )}
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 text-slate-300 hover:text-slate-100"
          >
            {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
            <span>{copied ? "Copiado" : "Copiar"}</span>
          </button>
        </div>
      </div>

      {canPreview && tab === "preview" ? (
        <iframe
          title="Code Preview"
          sandbox="allow-scripts"
          srcDoc={srcDoc}
          className={`w-full bg-white transition-all ${expanded ? "h-[460px]" : "h-64"}`}
        />
      ) : (
        <pre className="overflow-x-auto p-3 font-mono text-[12.5px] leading-5 text-zinc-200">
          <code>
            {code.split("\n").map((ln, idx) => (
              <div key={idx}>{highlightCodeLine(ln)}</div>
            ))}
          </code>
        </pre>
      )}
    </div>
  );
}

function renderTextSegment(text: string, segKey: number): React.ReactNode {
  const lines = text.split("\n");
  const nodes: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Bloco LaTeX (\[ ... \] ou $$ ... $$)
    if (trimmed.startsWith("\\[") || trimmed.startsWith("$$")) {
      const isBracket = trimmed.startsWith("\\[");
      const openTok = isBracket ? "\\[" : "$$";
      const closeTok = isBracket ? "\\]" : "$$";
      const afterOpen = trimmed.slice(openTok.length);
      if (afterOpen.includes(closeTok)) {
        const endIdx = afterOpen.indexOf(closeTok);
        const expr = afterOpen.slice(0, endIdx);
        nodes.push(
          <MathExpression
            key={`${segKey}-math-${i}`}
            expr={expr}
            displayMode
            className="my-3 overflow-x-auto rounded-xl border border-white/[0.08] bg-white/[0.02] px-4 py-2.5 text-center"
          />
        );
        i++;
        continue;
      }
      const mathLines: string[] = [afterOpen];
      let j = i + 1;
      let closed = false;
      while (j < lines.length) {
        const ln = lines[j];
        const cIdx = ln.indexOf(closeTok);
        if (cIdx !== -1) {
          mathLines.push(ln.slice(0, cIdx));
          closed = true;
          j++;
          break;
        }
        mathLines.push(ln);
        j++;
      }
      if (closed) {
        nodes.push(
          <MathExpression
            key={`${segKey}-math-${i}`}
            expr={mathLines.join("\n")}
            displayMode
            className="my-3 overflow-x-auto rounded-xl border border-white/[0.08] bg-white/[0.02] px-4 py-2.5 text-center"
          />
        );
      } else {
        nodes.push(
          <div
            key={`${segKey}-math-pending-${i}`}
            className="my-2 inline-flex items-center gap-2 rounded-xl border border-white/10 bg-[#121212] px-3 py-2 text-xs text-zinc-400"
          >
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
            <span>Formatando fórmula...</span>
          </div>
        );
      }
      i = j;
      continue;
    }

    // Tabela Markdown
    if (trimmed.startsWith("|") && i + 1 < lines.length && /^\|[\s:-]+\|/.test(lines[i + 1].trim())) {
      const parseRow = (r: string) =>
        r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const headers = parseRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        rows.push(parseRow(lines[i]));
        i++;
      }
      nodes.push(
        <div key={`${segKey}-tbl-${i}`} className="my-2.5 overflow-x-auto rounded-xl border border-white/10">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-white/10 bg-white/[0.04] text-zinc-300">
                {headers.map((h, hi) => (
                  <th key={hi} className="px-3 py-1.5 font-medium">{renderInline(h)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri} className="border-b border-white/5 last:border-none">
                  {row.map((cell, ci) => (
                    <td key={ci} className="px-3 py-1.5 text-zinc-200">{renderInline(cell)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Lista não ordenada
    if (/^[-*] /.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*] /.test(lines[i].trim())) {
        items.push(lines[i].trim().slice(2));
        i++;
      }
      nodes.push(
        <ul key={`${segKey}-ul-${i}`} className="my-1.5 list-disc space-y-0.5 pl-5 text-zinc-200">
          {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
        </ul>
      );
      continue;
    }

    // Lista ordenada
    if (/^\d+\.\s/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length) {
        if (/^\d+\.\s/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^\d+\.\s/, ""));
          i++;
        } else if (!lines[i].trim() && i + 1 < lines.length && /^\d+\.\s/.test(lines[i + 1].trim())) {
          // A linha em branco separa parágrafos, sem reiniciar a contagem.
          i++;
        } else {
          break;
        }
      }
      nodes.push(
        <ol key={`${segKey}-ol-${i}`} className="my-1.5 list-decimal space-y-0.5 pl-5 text-zinc-200">
          {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
        </ol>
      );
      continue;
    }

    if (trimmed === "---" || trimmed === "***") {
      nodes.push(<hr key={`${segKey}-hr-${i}`} className="my-3 border-white/10" />);
      i++;
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const body = renderInline(headingMatch[2]);
      const cls =
        level === 1
          ? "mt-4 text-lg font-bold text-white"
          : level === 2
          ? "mt-3.5 text-base font-semibold text-white"
          : level === 3
          ? "mt-3 text-[15px] font-semibold text-white"
          : "mt-2.5 text-[14px] font-semibold text-zinc-100";
      nodes.push(<div key={`${segKey}-h-${i}`} className={cls}>{body}</div>);
      i++;
      continue;
    }

    if (trimmed.startsWith("> ")) {
      nodes.push(
        <blockquote key={`${segKey}-bq-${i}`} className="my-1.5 border-l-2 border-emerald-500 pl-3 text-zinc-300">
          {renderInline(trimmed.slice(2))}
        </blockquote>
      );
      i++;
      continue;
    }

    nodes.push(<p key={`${segKey}-p-${i}`} className="leading-6 text-zinc-200">{renderInline(line)}</p>);
    i++;
  }

  return nodes;
}

function extractToolName(raw: string): string | undefined {
  const m = raw.match(/"(?:name|tool)"\s*:\s*"([a-zA-Z0-9_]+)"/);
  return m ? m[1] : undefined;
}

function looksLikeToolJson(raw: string, lang?: string): boolean {
  const l = (lang || "").toLowerCase();
  if (l && l !== "json" && l !== "tool_call" && l !== "tool") return false;
  return (
    /"(?:name|tool)"\s*:/.test(raw) ||
    /"(?:arguments|parameters)"\s*:/.test(raw) ||
    /<tool(?:s|_call)>/i.test(raw)
  );
}

export const MarkdownView: React.FC<{ content: string }> = ({ content }) => {
  if (!content) return null;

  const segments: Array<{
    type: "text" | "code" | "pending_code" | "pending_tool";
    lang?: string;
    filename?: string;
    toolName?: string;
    value: string;
  }> = [];
  const regex = /```([\w-]+)?(?:[: ]([^\r\n`]+))?\r?\n([\s\S]*?)```/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;

  while ((match = regex.exec(content)) !== null) {
    if (match.index > lastIdx) {
      segments.push({ type: "text", value: content.slice(lastIdx, match.index) });
    }
    const lang = match[1] || "";
    const body = match[3];
    if (looksLikeToolJson(body, lang)) {
      segments.push({
        type: "pending_tool",
        toolName: extractToolName(body),
        value: body,
      });
    } else {
      segments.push({
        type: "code",
        lang,
        filename: match[2]?.trim(),
        value: body,
      });
    }
    lastIdx = regex.lastIndex;
  }
  if (lastIdx < content.length) {
    const tail = content.slice(lastIdx);
    const openMatch = tail.match(/```([\w-]+)?(?:[: ]([^\r\n`]+))?(?:\r?\n|$)([\s\S]*)$/);
    if (openMatch && openMatch.index !== undefined) {
      if (openMatch.index > 0) {
        segments.push({ type: "text", value: tail.slice(0, openMatch.index) });
      }
      const openLang = openMatch[1] || "";
      const openBody = openMatch[3] || "";
      if (looksLikeToolJson(openBody, openLang)) {
        segments.push({
          type: "pending_tool",
          toolName: extractToolName(openBody),
          value: openBody,
        });
      } else {
        segments.push({
          type: "pending_code",
          lang: openLang,
          filename: openMatch[2]?.trim(),
          value: openBody,
        });
      }
    } else {
      const tagMatch = tail.match(/<tool(?:s|_call)>\s*([\s\S]*?)(?:<\/tool(?:s|_call)>|$)/i);
      const rawJsonMatch =
        !tagMatch
          ? tail.match(/(?:^|\n)\s*(\{\s*"(?:name|tool)"[\s\S]*)$/) ||
            tail.match(/^\s*(\{[\s\S]*)$/)
          : null;
      const toolMatch = tagMatch || rawJsonMatch;
      const candidateBody = toolMatch ? toolMatch[1] || toolMatch[0] : "";
      const isUnclosedBrace =
        Boolean(rawJsonMatch) &&
        (candidateBody.match(/\{/g)?.length || 0) > (candidateBody.match(/\}/g)?.length || 0);
      const isToolCandidate =
        Boolean(tagMatch) ||
        (Boolean(rawJsonMatch) && (isUnclosedBrace || looksLikeToolJson(candidateBody)));

      if (toolMatch && toolMatch.index !== undefined && isToolCandidate) {
        if (toolMatch.index > 0) {
          segments.push({ type: "text", value: tail.slice(0, toolMatch.index) });
        }
        segments.push({
          type: "pending_tool",
          toolName: extractToolName(candidateBody),
          value: candidateBody,
        });
      } else {
        segments.push({ type: "text", value: tail });
      }
    }
  }

  return (
    <div className="space-y-1.5 text-[14px]">
      {segments.map((seg, idx) =>
        seg.type === "code" ? (
          <CodeBlock key={idx} lang={seg.lang || ""} filename={seg.filename} code={seg.value} />
        ) : seg.type === "pending_tool" ? (
          <div
            key={idx}
            className="my-2.5 flex items-center justify-between rounded-xl border border-white/10 bg-[#151515] px-3.5 py-2.5 text-xs text-slate-300"
          >
            <div className="flex items-center gap-2">
              <Wrench className="h-4 w-4 animate-pulse text-amber-400" />
              <span className="animate-pulse font-medium">
                Preparando ferramenta{" "}
                {seg.toolName ? (
                  <span className="font-mono text-amber-300">{seg.toolName}</span>
                ) : (
                  ""
                )}
                ...
              </span>
            </div>
            <span className="font-mono text-[11px] text-slate-400">
              {seg.value ? `${seg.value.split("\n").length} linhas` : ""}
            </span>
          </div>
        ) : seg.type === "pending_code" ? (
          <div
            key={idx}
            className="my-2.5 flex items-center justify-between rounded-xl border border-white/10 bg-[#151515] px-3.5 py-2.5 text-xs text-slate-300"
          >
            <div className="flex items-center gap-2">
              <Code2 className="h-4 w-4 animate-pulse text-emerald-400" />
              <span className="animate-pulse font-medium">
                Gerando código{" "}
                {seg.filename ? (
                  <span className="font-mono text-emerald-300">{seg.filename}</span>
                ) : seg.lang ? (
                  seg.lang.toUpperCase()
                ) : (
                  ""
                )}
                ...
              </span>
            </div>
            <span className="font-mono text-[11px] text-slate-400">
              {seg.value ? `${seg.value.split("\n").length} linhas` : ""}
            </span>
          </div>
        ) : (
          <React.Fragment key={idx}>{renderTextSegment(seg.value, idx)}</React.Fragment>
        )
      )}
    </div>
  );
};
