import { fireEvent, screen, within } from "@testing-library/dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createApp, h, nextTick, shallowReactive } from "vue";
import { type Days, toDate, toDay } from "@/chart/days";
import StepChart from "@/chart/step-chart.vue";
import { formatShortDay } from "@/lib/format";
import { mount } from "@/testing/mount";
import { motion } from "@/testing/setup";

const START = toDay("2027-01-28");
const CAPTION = "What happened";

const daysAt = (today: number): Days => ({
  first: START - 10,
  last: START + 60,
  today,
  stretches: [
    { from: START - 10, days: 11, level: "pro", note: "Free trial", late: false },
    { from: START + 1, days: 60, level: "pro", note: "$10.00 a month", late: false },
  ],
  marks: [
    { day: START, tone: "good", label: "Trial started", more: 1, planned: false },
    { day: START + 1, tone: "bad", label: "Payment failed", more: 0, planned: false },
    { day: START + 9, tone: "good", label: "Next payment", more: 0, planned: true },
  ],
});

function show(today: number, more: { begins?: number; fit?: boolean; linked?: boolean } = {}) {
  const props = shallowReactive({
    caption: CAPTION,
    days: daysAt(today),
    label: "Your days",
    movingTo: null as number | null,
    ...more,
  });
  mount(createApp(() => h(StepChart, props)));
  return {
    move: (day: number, movingTo: number | null = null) => {
      Object.assign(props, { days: daysAt(day), movingTo });
      return nextTick();
    },
  };
}

const region = () => screen.getByRole("region", { name: "Your days" });
const flag = () => document.querySelector(".date")?.textContent;
const dateOf = (day: number) => formatShortDay(toDate(day));

describe("the chart", () => {
  it("links each mark to its day", () => {
    show(START, { linked: true });
    expect(
      screen.getByRole("link", { name: "28 January: Trial started and 1 more" }),
    ).toHaveAttribute("href", `#day-${START}`);
    expect(screen.queryByRole("link", { name: /Next payment/ })).not.toBeInTheDocument();
    expect(screen.getByText("6 February: Next payment")).toBeInTheDocument();
  });

  it("tells a screen reader which plan was on when", () => {
    show(START + 1);
    const items = within(region()).getAllByRole("listitem");
    expect(items.slice(-2).map(({ textContent }) => textContent)).toEqual([
      "Pro, free trial, until 29 January",
      "Pro, $10.00 a month, from 29 January",
    ]);
  });

  it("says what is on under the mouse", async () => {
    show(START);
    const svg = region().querySelector("svg") as SVGElement;
    const move = (clientX: number, pointerType = "mouse") =>
      fireEvent(svg, new PointerEvent("pointermove", { bubbles: true, clientX, pointerType }));
    move(12 * 7 + 1);
    await nextTick();
    expect(
      screen.getByText("Saturday, 30 January: Pro, $10.00 a month, if nothing changes"),
    ).toBeVisible();
    fireEvent(svg.parentElement as HTMLElement, new PointerEvent("pointerleave"));
    await nextTick();
    expect(screen.getByText(CAPTION)).toBeVisible();
    move(12 * 7 + 1, "touch");
    await nextTick();
    expect(screen.getByText(CAPTION)).toBeVisible();
  });

  it("can be pulled with the mouse without opening the mark under it", () => {
    show(START, { linked: true });
    const mark = screen.getByRole("link", { name: /Trial started/ });
    const before = region().scrollLeft;
    const pull = (movementX: number) => {
      fireEvent(mark, new PointerEvent("pointerdown", { bubbles: true }));
      const move = new PointerEvent("pointermove", {
        bubbles: true,
        buttons: 1,
        movementX,
        pointerType: "mouse",
      });
      Object.defineProperty(move, "movementX", { value: movementX });
      fireEvent(mark, move);
      return fireEvent.click(mark);
    };
    expect(pull(-30)).toBe(false);
    expect(region().scrollLeft).toBe(before + 30);
    fireEvent.keyDown(mark, { key: "Enter" });
    expect(fireEvent.click(mark)).toBe(true);
    expect(pull(-2)).toBe(true);
  });

  it("only takes the keyboard's focus when it can be scrolled", () => {
    show(START, { fit: true });
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
    expect(document.querySelector("[tabindex]")).not.toBeInTheDocument();
  });
});

describe("skipping ahead", () => {
  beforeEach(() => {
    motion.reduced = false;
    vi.useFakeTimers();
  });
  afterEach(() => {
    motion.reduced = true;
    vi.useRealTimers();
  });

  const pass = async (time: number) => {
    vi.advanceTimersByTime(time);
    await nextTick();
  };

  it("passes the days on the way", async () => {
    const { move } = show(START);
    expect(flag()).toBe(dateOf(START));
    await move(START + 7);
    await pass(300);
    expect([1, 2, 3, 4, 5, 6].map((day) => dateOf(START + day))).toContain(flag());
    await pass(3_000);
    expect(flag()).toBe(dateOf(START + 7));
  });

  it("sets off while the clock is still moving and goes on when it has arrived", async () => {
    const { move } = show(START);
    await move(START, START + 10);
    await pass(2_000);
    expect(flag()).toBe(dateOf(START + 2));
    await pass(60_000);
    expect(flag()).toBe(dateOf(START + 7));
    await move(START + 10);
    await pass(3_000);
    expect(flag()).toBe(dateOf(START + 10));
  });

  it("goes back when the clock never arrived", async () => {
    const { move } = show(START);
    await move(START, START + 10);
    await pass(60_000);
    await move(START);
    await pass(3_000);
    expect(flag()).toBe(dateOf(START));
  });

  it("can begin on an earlier day", async () => {
    show(START, { begins: START - 8, fit: true });
    expect(flag()).toBe(dateOf(START - 8));
    expect(screen.queryByText(/Trial started/)).not.toBeInTheDocument();
    await pass(3_000);
    expect(flag()).toBe(dateOf(START));
    expect(screen.getByText("28 January: Trial started and 1 more")).toBeInTheDocument();
  });

  it("jumps for visitors who don't want motion", async () => {
    motion.reduced = true;
    const { move } = show(START, { begins: START - 8 });
    expect(flag()).toBe(dateOf(START));
    await move(START + 7);
    expect(flag()).toBe(dateOf(START + 7));
  });
});
