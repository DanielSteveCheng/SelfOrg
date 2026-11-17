// Claude's replies (Ask answers, the Learn tutor) rendered as Markdown: bold, lists, headings,
// code, tables. Raw HTML in the text is never rendered (markdown-it escapes it). Extras:
// [n] citations become buttons (onCite), [[wikilinks]] open notes, web links open in the browser.
import MarkdownIt from "markdown-it";
import { useMemo } from "react";
import { api, desktop } from "../api";
import { useApp } from "../context";

const md = new MarkdownIt({ html: false, linkify: true, breaks: true, typographer: false });

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// Plain text runs: turn "[3]" and "[[Note|label]]" into clickable spans (escaped first).
md.renderer.rules.text = (tokens, idx, _opts, env: { cite?: boolean }) =>
  esc(tokens[idx].content)
    .replace(/\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g, (_m, target: string, label?: string) =>
      `<a href="#" data-wiki="${esc(target.trim())}">${esc((label ?? target).trim())}</a>`)
    .replace(/\[(\d{1,3})\]/g, (m, n: string) => (env.cite ? `<button type="button" class="so-cite" data-cite="${n}">${m}</button>` : m));

export default function Markdown({ text, onCite, className = "" }: { text: string; onCite?(n: number): void; className?: string }) {
  const { navigate } = useApp();
  const cite = !!onCite;
  const html = useMemo(() => md.render(text, { cite }), [text, cite]);

  const onClick = async (e: React.MouseEvent) => {
    const el = e.target as HTMLElement;
    const cite = el.closest<HTMLElement>("[data-cite]");
    if (cite && onCite) {
      e.preventDefault();
      return onCite(Number(cite.dataset.cite));
    }
    const wiki = el.closest<HTMLElement>("[data-wiki]");
    if (wiki) {
      e.preventDefault();
      try {
        const { path } = await api.get<{ path: string }>(`/notes/link?target=${encodeURIComponent(wiki.dataset.wiki!)}`);
        navigate({ kind: "note", path });
      } catch {
        /* no such note: nothing to open */
      }
      return;
    }
    const a = el.closest("a");
    if (a) {
      e.preventDefault(); // never navigate the app window
      const href = a.getAttribute("href") ?? "";
      if (/^https?:\/\//.test(href)) desktop.openExternal(href);
    }
  };

  // eslint-disable-next-line react/no-danger -- markdown-it with html:false escapes everything but its own markup
  return <div className={`so-md ${className}`} onClick={(e) => void onClick(e)} dangerouslySetInnerHTML={{ __html: html }} />;
}
