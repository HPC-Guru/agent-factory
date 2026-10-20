import { Fragment, type ReactNode } from "react";

/**
 * Minimal Markdown renderer for agent answers. Builds React elements directly (no HTML
 * injection), supporting what the Runtime graph emits: paragraphs, headings, bullet and
 * numbered lists, block quotes, fenced code, **bold**, *italic*, `code`, [links](https://…),
 * and evidence citations such as [E1] which render as chips via `renderCitation`.
 */
export interface MarkdownProps {
  text: string;
  renderCitation?: (id: string, key: string) => ReactNode;
  className?: string;
}

const INLINE =
  /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[[^\]]+\]\((https?:\/\/[^)\s]+)\)|\[(?:E|S)\d+(?:\s*,\s*(?:E|S)\d+)*\])/g;

function inline(text: string, renderCitation: MarkdownProps["renderCitation"], keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  INLINE.lastIndex = 0;
  while ((match = INLINE.exec(text)) !== null) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    const key = `${keyPrefix}-${i++}`;
    if (token.startsWith("**")) out.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith("`"))
      out.push(
        <code key={key} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">
          {token.slice(1, -1)}
        </code>,
      );
    else if (token.startsWith("*")) out.push(<em key={key}>{token.slice(1, -1)}</em>);
    else if (match[2]) {
      const label = token.slice(1, token.indexOf("]"));
      out.push(
        <a
          key={key}
          href={match[2]}
          target="_blank"
          rel="noreferrer noopener"
          className="text-signal-ink underline underline-offset-4"
        >
          {label}
        </a>,
      );
    } else {
      const ids = token.slice(1, -1).split(/\s*,\s*/);
      out.push(
        <Fragment key={key}>
          {ids.map((id) =>
            renderCitation ? renderCitation(id, `${key}-${id}`) : <sup key={`${key}-${id}`}>[{id}]</sup>,
          )}
        </Fragment>,
      );
    }
    last = match.index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

type Block =
  | { kind: "p"; lines: string[] }
  | { kind: "h"; level: number; text: string }
  | { kind: "ul" | "ol"; items: string[] }
  | { kind: "quote"; lines: string[] }
  | { kind: "code"; lines: string[] };

function parse(text: string): Block[] {
  const blocks: Block[] = [];
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) body.push(lines[i++]);
      i += 1;
      blocks.push({ kind: "code", lines: body });
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      blocks.push({ kind: "h", level: heading[1].length, text: heading[2] });
      i += 1;
      continue;
    }
    if (/^\s*[-*•]\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items: string[] = [];
      while (i < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*•]\s+/).test(lines[i])) {
        items.push(lines[i].replace(ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*•]\s+/, ""));
        i += 1;
      }
      blocks.push({ kind: ordered ? "ol" : "ul", items });
      continue;
    }
    if (line.startsWith(">")) {
      const body: string[] = [];
      while (i < lines.length && lines[i].startsWith(">")) body.push(lines[i++].replace(/^>\s?/, ""));
      blocks.push({ kind: "quote", lines: body });
      continue;
    }
    if (!line.trim()) {
      i += 1;
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|>|\s*[-*•]\s+|\s*\d+[.)]\s+)/.test(lines[i])) {
      para.push(lines[i++]);
    }
    blocks.push({ kind: "p", lines: para });
  }
  return blocks;
}

export function Markdown({ text, renderCitation, className }: MarkdownProps) {
  const blocks = parse(text);
  return (
    <div className={className}>
      {blocks.map((block, b) => {
        const key = `b${b}`;
        switch (block.kind) {
          case "h": {
            const size = block.level <= 2 ? "text-lg" : "text-base";
            return (
              <p
                key={key}
                role="heading"
                aria-level={block.level + 2}
                className={`mt-4 mb-1.5 font-semibold first:mt-0 ${size}`}
              >
                {inline(block.text, renderCitation, key)}
              </p>
            );
          }
          case "ul":
          case "ol": {
            const List = block.kind;
            return (
              <List
                key={key}
                className={`my-2 flex flex-col gap-1 pl-5 ${block.kind === "ul" ? "list-disc" : "list-decimal"} marker:text-muted-foreground`}
              >
                {block.items.map((item, j) => (
                  <li key={j}>{inline(item, renderCitation, `${key}-${j}`)}</li>
                ))}
              </List>
            );
          }
          case "quote":
            return (
              <blockquote key={key} className="my-2 border-l-2 border-signal/60 pl-3 text-muted-foreground">
                {inline(block.lines.join(" "), renderCitation, key)}
              </blockquote>
            );
          case "code":
            return (
              <pre
                key={key}
                className="my-2 overflow-x-auto rounded-lg bg-sunken p-3 font-mono text-[13px] leading-relaxed"
              >
                <code>{block.lines.join("\n")}</code>
              </pre>
            );
          default:
            return (
              <p key={key} className="my-2 first:mt-0 last:mb-0">
                {block.lines.map((line, j) => (
                  <Fragment key={j}>
                    {j > 0 && <br />}
                    {inline(line, renderCitation, `${key}-${j}`)}
                  </Fragment>
                ))}
              </p>
            );
        }
      })}
    </div>
  );
}
