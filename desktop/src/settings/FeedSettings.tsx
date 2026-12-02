// Settings → Feed: daily search, the OpenAlex key (this computer only), news and its reputable sites.
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useToast } from "../components/toast";
import { Button, inputCls } from "../components/ui";
import type { FeedConfig } from "../types";
import { Group, Row, Toggle } from "./controls";

/** The Feed tab's settings: synced ones in <vault>/_feed/feed.json, the OpenAlex key on this computer. */
export default function FeedSettings() {
  const toast = useToast();
  const [cfg, setCfg] = useState<FeedConfig | null>(null);
  const [key, setKey] = useState("");
  const [sources, setSources] = useState("");
  useEffect(() => {
    void api.get<{ config: FeedConfig }>("/feed").then((d) => {
      setCfg(d.config);
      setSources(d.config.news_sources.join("\n"));
    });
  }, []);
  const save = async (patch: Partial<FeedConfig>) => {
    try {
      const r = await api.put<{ config: FeedConfig }>("/feed/config", patch);
      setCfg(r.config);
      setSources(r.config.news_sources.join("\n"));
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };
  if (!cfg) return null;
  return (
    <>
      <Group title="Searching">
        <Row label="Look for new articles every day" hint="In the background, once a day. ↻ on the Feed tab searches right away.">
          <Toggle label="Look for new articles every day" checked={cfg.daily} onChange={(v) => void save({ daily: v })} />
        </Row>
        <Row label="OpenAlex key (optional)" hint="Adds OpenAlex's 250 million papers to arXiv and Semantic Scholar. The key is free at openalex.org/settings/api. It stays on this computer.">
          <span className="flex gap-2">
            <input className={inputCls} type="password" aria-label="OpenAlex key" value={key} onChange={(e) => setKey(e.target.value)}
              placeholder={cfg.has_key ? "Saved (type to replace)" : "Paste your key"} />
            <Button onClick={async () => {
              const r = await api.put<{ has_key: boolean }>("/feed/key", { openalex_key: key });
              setCfg({ ...cfg, has_key: r.has_key });
              setKey("");
              toast(r.has_key ? "OpenAlex key saved." : "OpenAlex key removed.", { kind: "success" });
            }}>{key ? "Save" : cfg.has_key ? "Remove" : "Save"}</Button>
          </span>
        </Row>
      </Group>
      <Group title="News">
        <Row label="Include news articles" hint="Headlines from Google News, only from the sites below.">
          <Toggle label="Include news articles" checked={cfg.news} onChange={(v) => void save({ news: v })} />
        </Row>
        <Row label="Reputable news sites" hint="One site per line (e.g. nature.com). Subdomains count. Saved when you click away.">
          <textarea className={`${inputCls} h-40 font-mono text-[0.8rem]`} aria-label="Reputable news sites" value={sources}
            disabled={!cfg.news} onChange={(e) => setSources(e.target.value)}
            onBlur={() => void save({ news_sources: sources.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean) })} />
        </Row>
      </Group>
    </>
  );
}

