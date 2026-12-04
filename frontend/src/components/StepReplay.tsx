import { useEffect, useState } from "react";
import { Pause, Play, SkipBack, SkipForward } from "lucide-react";
import { artifactUrl } from "@/lib/api";
import type { Step } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { ScreenshotView } from "@/components/ScreenshotView";
import { EmptyState } from "@/components/states";

/** Scrub through step screenshots like a video. */
export function StepReplay({ runId, steps }: { runId: string; steps: Step[] }) {
  const frames = steps.filter((s) => s.screenshot);
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => setI((x) => (x + 1 >= frames.length ? (setPlaying(false), x) : x + 1)), 900);
    return () => clearInterval(t);
  }, [playing, frames.length]);
  if (frames.length === 0) return <EmptyState title="No screenshots recorded" />;
  const f = frames[Math.min(i, frames.length - 1)];
  return (
    <div className="space-y-3">
      <ScreenshotView src={artifactUrl(runId, f.screenshot!)} element={f.element} alt={`Step ${f.index}`} />
      <div className="flex items-center gap-2">
        <Button size="icon" variant="outline" aria-label="Previous step" onClick={() => setI(Math.max(0, i - 1))}>
          <SkipBack />
        </Button>
        <Button size="icon" variant="outline" aria-label={playing ? "Pause replay" : "Play replay"} onClick={() => setPlaying((p) => !p)}>
          {playing ? <Pause /> : <Play />}
        </Button>
        <Button size="icon" variant="outline" aria-label="Next step" onClick={() => setI(Math.min(frames.length - 1, i + 1))}>
          <SkipForward />
        </Button>
        <input
          type="range"
          min={0}
          max={frames.length - 1}
          value={Math.min(i, frames.length - 1)}
          onChange={(e) => setI(Number(e.target.value))}
          className="flex-1 accent-[var(--accent)]"
          aria-label="Replay position"
        />
        <span className="w-20 text-right font-mono text-xs tabular-nums text-fg-muted">
          {i + 1}/{frames.length}
        </span>
      </div>
      <p className="text-sm">
        <span className="font-mono text-xs text-fg-muted">#{f.index}</span> {f.description}
        {f.reasoning && <span className="block text-xs text-fg-muted">{f.reasoning}</span>}
      </p>
    </div>
  );
}
