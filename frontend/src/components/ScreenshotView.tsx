import { useEffect, useRef, useState } from "react";
import { ImageOff } from "lucide-react";
import type { StepElement } from "@/lib/types";
import { cn, scaleBounds } from "@/lib/utils";

/** Screenshot with the targeted element highlighted. Bounds are in screenshot pixels and scaled to the rendered size. */
export function ScreenshotView({
  src,
  element,
  className,
  alt = "Screenshot of the app",
}: {
  src: string | null;
  element?: StepElement | null;
  className?: string;
  alt?: string;
}) {
  const imgRef = useRef<HTMLImageElement>(null);
  const [natural, setNatural] = useState({ width: 0, height: 0 });
  const [rendered, setRendered] = useState({ width: 0, height: 0 });
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  useEffect(() => {
    const img = imgRef.current;
    if (!img || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setRendered({ width: img.clientWidth, height: img.clientHeight }));
    ro.observe(img);
    return () => ro.disconnect();
  }, [src]);

  if (!src || failed) {
    return (
      <div className={cn("flex aspect-[16/10] items-center justify-center rounded-md border border-dashed border-border text-fg-muted", className)}>
        <div className="flex flex-col items-center gap-1 text-xs">
          <ImageOff className="size-5" />
          {src ? "Screenshot unavailable" : "No screenshot yet"}
        </div>
      </div>
    );
  }
  const box = element?.bounds ? scaleBounds(element.bounds, natural, rendered) : null;
  return (
    <div className={cn("relative overflow-hidden rounded-md border border-border bg-muted", className)}>
      <img
        ref={imgRef}
        src={src}
        alt={alt}
        className="block h-auto w-full"
        onLoad={(e) => {
          const t = e.currentTarget;
          setNatural({ width: t.naturalWidth, height: t.naturalHeight });
          setRendered({ width: t.clientWidth, height: t.clientHeight });
        }}
        onError={() => setFailed(true)}
      />
      {box && box.width > 0 && (
        <div
          data-testid="element-highlight"
          className="pointer-events-none absolute rounded-sm ring-2 ring-fuchsia-500 bg-fuchsia-500/10 shadow-[0_0_0_9999px_rgba(0,0,0,0.12)]"
          style={{ left: box.left, top: box.top, width: box.width, height: box.height }}
        >
          {element?.label && (
            <span className="absolute -top-5 left-0 max-w-[260px] truncate rounded bg-fuchsia-600 px-1 text-[10px] text-white">
              {element.role}: {element.label}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
