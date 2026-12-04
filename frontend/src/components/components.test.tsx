import { render, screen, fireEvent } from "@testing-library/react";
import { SeverityBadge, SeverityCounts, StatusBadge } from "@/components/badges";
import { BudgetBars } from "@/components/BudgetBars";
import { ScreenshotView } from "@/components/ScreenshotView";
import { ValidationPanel, YamlEditor } from "@/components/YamlEditor";
import { AppMapGraph, layoutCircle } from "@/components/AppMapGraph";
import { StepTimeline } from "@/components/StepTimeline";
import { EmptyState, ErrorState } from "@/components/states";
import type { Step, Validation } from "@/lib/types";

describe("badges", () => {
  it("renders severity with a consistent color per level", () => {
    const { rerender } = render(<SeverityBadge severity="critical" />);
    const el = screen.getByText("critical");
    expect(el).toHaveAttribute("data-severity", "critical");
    expect(el.className).toMatch(/red/);
    rerender(<SeverityBadge severity="minor" />);
    expect(screen.getByText("minor").className).toMatch(/yellow/);
  });

  it("renders status badges and pulses for running", () => {
    const { container } = render(<StatusBadge status="running" />);
    expect(screen.getByText("running")).toBeInTheDocument();
    expect(container.querySelector(".animate-pulse")).not.toBeNull();
    render(<StatusBadge status="awaiting_approval" />);
    expect(screen.getByText("awaiting approval")).toBeInTheDocument();
  });

  it("summarises severity counts", () => {
    const { rerender } = render(<SeverityCounts counts={{ critical: 0, major: 2, minor: 1, trivial: 0 }} />);
    expect(screen.getByTitle("major")).toHaveTextContent("2");
    expect(screen.queryByTitle("critical")).toBeNull();
    rerender(<SeverityCounts counts={{}} />);
    expect(screen.getByText("none")).toBeInTheDocument();
  });
});

describe("BudgetBars", () => {
  it("shows usage and progress per budget", () => {
    render(
      <BudgetBars budget={{ steps: 15, max_steps: 60, minutes: 3.25, max_minutes: 15, cost_usd: 1.9, max_cost_usd: 2, screens: 4, screens_total: 6 }} />,
    );
    expect(screen.getByTestId("budget-steps")).toHaveTextContent("15 / 60");
    expect(screen.getByTestId("budget-time")).toHaveTextContent("3.3 / 15 min");
    expect(screen.getByTestId("budget-cost")).toHaveTextContent("$1.90 / $2.00");
    expect(screen.getByTestId("budget-screens")).toHaveTextContent("4");
    const bars = screen.getAllByRole("progressbar");
    expect(bars[0]).toHaveAttribute("aria-valuenow", "25");
    expect(bars[2]).toHaveAttribute("aria-valuenow", "95");
    expect(bars[2].firstElementChild!.className).toMatch(/red/);
  });

  it("handles missing budget values", () => {
    render(<BudgetBars budget={{}} />);
    expect(screen.getAllByRole("progressbar")[0]).toHaveAttribute("aria-valuenow", "0");
  });
});

describe("ScreenshotView", () => {
  it("highlights the targeted element scaled to the rendered image", () => {
    render(<ScreenshotView src="/shot.png" element={{ id: "e3", role: "button", label: "Add to cart", bounds: { x: 100, y: 50, width: 200, height: 40 } }} />);
    const img = screen.getByRole("img") as HTMLImageElement;
    Object.defineProperty(img, "naturalWidth", { value: 1280 });
    Object.defineProperty(img, "naturalHeight", { value: 800 });
    Object.defineProperty(img, "clientWidth", { value: 640 });
    Object.defineProperty(img, "clientHeight", { value: 400 });
    fireEvent.load(img);
    const box = screen.getByTestId("element-highlight");
    expect(box.style.left).toBe("50px");
    expect(box.style.top).toBe("25px");
    expect(box.style.width).toBe("100px");
    expect(box.style.height).toBe("20px");
    expect(box).toHaveTextContent("button: Add to cart");
  });

  it("shows a placeholder without a screenshot or on error", () => {
    const { rerender } = render(<ScreenshotView src={null} />);
    expect(screen.getByText("No screenshot yet")).toBeInTheDocument();
    rerender(<ScreenshotView src="/missing.png" />);
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByText("Screenshot unavailable")).toBeInTheDocument();
  });
});

describe("YAML editor + validation display", () => {
  it("shows line numbers and marks the error line", () => {
    const onChange = vi.fn();
    const { container } = render(<YamlEditor value={"id: X\ntitle: [\n"} onChange={onChange} errorLine={2} />);
    expect(container.textContent).toContain("123");
    const marked = Array.from(container.querySelectorAll("div")).find((d) => d.className.includes("bg-red-500/20"));
    expect(marked?.textContent).toBe("2");
    fireEvent.change(screen.getByLabelText("Test case YAML"), { target: { value: "id: Y" } });
    expect(onChange).toHaveBeenCalledWith("id: Y");
  });

  it("renders validation errors", () => {
    const v: Validation = { valid: false, errors: [{ message: "steps: List should have at least 1 item", line: null }], parsed: null };
    render(<ValidationPanel validation={v} />);
    expect(screen.getByRole("alert")).toHaveTextContent("steps: List should have at least 1 item");
  });

  it("renders the parsed checklist preview", () => {
    const v: Validation = {
      valid: true,
      errors: [],
      parsed: {
        id: "TC-1",
        title: "Coupon",
        platforms: ["web"],
        tags: ["smoke"],
        preconditions: "Logged in",
        explore_after: 5,
        checklist: [
          { index: 1, kind: "step", text: "Open the cart" },
          { index: 2, kind: "expect", text: "Total is reduced" },
        ],
      },
    };
    render(<ValidationPanel validation={v} />);
    expect(screen.getByText("Valid test case")).toBeInTheDocument();
    expect(screen.getByText("Open the cart")).toBeInTheDocument();
    expect(screen.getByText("Expect")).toBeInTheDocument();
    expect(screen.getByText("explore after: 5")).toBeInTheDocument();
    expect(screen.getByText("#smoke")).toBeInTheDocument();
  });
});

describe("AppMapGraph", () => {
  it("lays nodes out on a circle", () => {
    const pts = layoutCircle(4, 200, 200, 0);
    expect(pts[0].x).toBeCloseTo(100);
    expect(pts[0].y).toBeCloseTo(0);
    expect(pts[2].y).toBeCloseTo(200);
    expect(layoutCircle(1, 100, 50)).toEqual([{ x: 50, y: 25 }]);
  });

  it("renders screens and transitions", () => {
    render(
      <AppMapGraph
        graph={{
          nodes: [
            { id: "a", name: "Login", location: "/login.html", visits: 1, coverage: 1 },
            { id: "b", name: "Products", location: "/products.html", visits: 2, coverage: 0.5 },
          ],
          edges: [{ source: "a", target: "b", action: "Tap Sign in", count: 1 }],
        }}
        current="b"
      />,
    );
    expect(screen.getByRole("img", { name: "App map: 2 screens, 1 transitions" })).toBeInTheDocument();
    expect(screen.getByText("Products")).toBeInTheDocument();
  });

  it("has an empty state", () => {
    render(<AppMapGraph graph={{ nodes: [], edges: [] }} />);
    expect(screen.getByText("No screens discovered yet.")).toBeInTheDocument();
  });
});

describe("StepTimeline", () => {
  const step = (i: number, extra: Partial<Step> = {}): Step => ({
    index: i,
    phase: "explore",
    action: { type: "tap" },
    description: `Tap thing ${i}`,
    reasoning: "because",
    ok: true,
    error: null,
    screenshot: `steps/000${i}.png`,
    fingerprint: "f",
    screen_name: "Products",
    url: null,
    element: null,
    finding_ids: [],
    oracle_hits: [],
    duration_ms: 100,
    tokens_in: 0,
    tokens_out: 0,
    cost_usd: 0,
    is_reset: false,
    test_case_id: null,
    checklist_item: null,
    started_at: 0,
    ...extra,
  });

  it("lists steps with oracle hits and errors and selects on click", () => {
    const onSelect = vi.fn();
    render(
      <StepTimeline
        steps={[step(1), step(2, { ok: false, error: "rejected: outside allowed hosts", oracle_hits: ["Console error: boom"] })]}
        selected={1}
        onSelect={onSelect}
        follow={false}
      />,
    );
    expect(screen.getAllByTestId("step-item")).toHaveLength(2);
    expect(screen.getByText("Console error: boom")).toBeInTheDocument();
    expect(screen.getByText("rejected: outside allowed hosts")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Tap thing 2"));
    expect(onSelect).toHaveBeenCalledWith(2);
  });

  it("shows a waiting state", () => {
    render(<StepTimeline steps={[]} selected={null} onSelect={() => {}} follow />);
    expect(screen.getByText("Waiting for the first step…")).toBeInTheDocument();
  });
});

describe("states", () => {
  it("renders empty and error states", () => {
    const retry = vi.fn();
    render(
      <>
        <EmptyState title="Nothing here" description="desc" />
        <ErrorState error={new Error("boom")} onRetry={retry} />
      </>,
    );
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("boom");
    fireEvent.click(screen.getByText("Retry"));
    expect(retry).toHaveBeenCalled();
  });
});
