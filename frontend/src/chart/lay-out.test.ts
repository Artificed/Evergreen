import { describe, expect, it } from "vitest";
import { type Days, type Level, type Mark, type Stretch, toDay } from "@/chart/days";
import { FLAG, layOutChart, scaleFor, scaleToFit, topOf, type View } from "@/chart/lay-out";

const MONDAY = toDay("2027-01-04");
const FIRST = MONDAY - 40;
const WIDE = scaleFor(1_000);
const ROOM = 1_400;
const LATE_DAYS = 7;
const FADE = 28;

const stretch = (from: number, days: number, level: Level, note: string | null): Stretch => ({
  from: MONDAY + from,
  days,
  level,
  note,
  late: level === "read_only",
});

const mark = (day: number, label: string, changes: Partial<Mark> = {}): Mark => ({
  day: MONDAY + day,
  label,
  tone: "good",
  more: 0,
  planned: false,
  ...changes,
});

function layOut(stretches: Stretch[], marks: Mark[], view: Partial<View> = {}) {
  const days: Days = { first: FIRST, last: MONDAY + 79, today: MONDAY, stretches, marks };
  const today = MONDAY + 20;
  return layOutChart(days, {
    ...WIDE,
    day: today,
    room: ROOM,
    widthOf: (text) => text.length * 7,
    ...view,
  });
}

const FREE = stretch(-40, 40, "free", null);
const PRO = stretch(0, 80, "pro", "$10.00 a month");

const rowsOf = ({ marks }: ReturnType<typeof layOut>) =>
  marks.map(({ label, line }) => label && (line - 8 - label.bottom) / 24);

describe("the labels", () => {
  it("sit right above the line, and the older ones move up when they would touch", () => {
    const far = layOut([FREE, PRO], [mark(0, "Trial started"), mark(9, "Paid")]);
    expect(rowsOf(far)).toEqual([0, 0]);
    const close = layOut([FREE, PRO], [mark(0, "Trial started"), mark(3, "Paid"), mark(4, "Kept")]);
    expect(rowsOf(close)).toEqual([2, 1, 0]);
  });

  it("are never crossed by the line that leads to another one", () => {
    const { marks } = layOut(
      [FREE, PRO],
      [mark(0, "Trial started"), mark(4, "Trial ends soon"), mark(7, "Paid late")],
    );
    const crossed = marks.flatMap(({ at, label, line }) =>
      marks.filter(({ label: other }) => {
        const isBetween = other && label && other.top < line && other.top > label.top;
        return isBetween && other.left < at && at < other.right;
      }),
    );
    expect(marks.every(({ label }) => label)).toBe(true);
    expect(crossed).toEqual([]);
  });

  it("don't cross the line of another plan", () => {
    const chart = layOut(
      [FREE, stretch(0, 3, "pro", null), stretch(3, 77, "team", null)],
      [mark(0, "Trial started"), mark(3, "Changed to Team")],
    );
    const [trial, team] = chart.marks;
    expect(trial?.label?.bottom).toBeLessThan(topOf("team"));
    expect(rowsOf(chart)).toEqual([3, 0]);
    expect(team?.label?.left).toBe((team?.at ?? 0) - 4);
  });

  it("stand beside the line where the access ends", () => {
    const chart = layOut([PRO, stretch(7, 73, "read_only", null)], [mark(7, "Read only")]);
    expect(rowsOf(chart)).toEqual([0]);
    expect(chart.marks[0]?.label?.left).toBeGreaterThan(chart.marks[0]?.at ?? 0);
  });

  it("turn to the left at the edge of the screen", () => {
    for (const share of [0.95, 0.984]) {
      const { left, marks } = layOut([PRO], [mark(20, "Paid $10.00")], { room: 700, share });
      expect(marks[0]?.at).toBeLessThan(left + 700);
      expect(marks[0]?.label?.right).toBeLessThanOrEqual(left + 700);
    }
  });

  it("leave the screen together with their dot", () => {
    const both = [mark(1, "Trial started"), mark(5, "Paid")];
    const { left, marks } = layOut([PRO], both, { room: 1_000 });
    const [gone, seen] = marks;
    expect(gone?.at).toBeLessThan(left);
    expect(gone?.label?.right).toBeLessThan(left);
    expect(seen?.label?.left).toBe((seen?.at ?? 0) - 4);
  });

  it("lose their words when there's no room at all, the oldest first, but not their dot", () => {
    const crowd = Array.from({ length: 8 }, (_, day) => mark(day, "Changed to Team"));
    const { marks } = layOut([stretch(-40, 120, "team", null)], crowd);
    expect(marks.map(({ label }) => label !== null)).toEqual([
      false,
      false,
      false,
      false,
      false,
      false,
      true,
      true,
    ]);
  });

  it("appear when the line has reached their day", () => {
    const marks = [mark(5, "Paid"), mark(21, "Kept"), mark(30, "Next payment", { planned: true })];
    const shown = (day: number) =>
      layOut([PRO], marks, { day: MONDAY + day }).marks.map(({ mark: { label } }) => label);
    expect(shown(4)).toEqual(["Next payment"]);
    expect(shown(20)).toEqual(["Paid", "Next payment"]);
    expect(shown(21)).toEqual(["Paid", "Kept", "Next payment"]);
  });
});

describe("the notes", () => {
  it("make way for the line of today", () => {
    const { notes, today } = layOut([FREE, PRO], [], { day: MONDAY + 2 });
    expect(notes).toMatchObject([{ left: today + 8, text: "$10.00 a month" }]);
    expect(layOut([FREE, PRO], []).notes).toMatchObject([{ left: 40 * 17 + 9 }]);
  });

  it("are left out when the stretch is too short", () => {
    expect(layOut([stretch(0, 4, "pro", "Free trial")], []).notes).toEqual([]);
  });

  it("only name the read only days before they come", () => {
    const readOnly = stretch(30, 50, "read_only", "Read only");
    expect(layOut([PRO, readOnly], []).notes).toHaveLength(2);
    expect(layOut([PRO, readOnly], [], { day: MONDAY + 30 }).notes).toHaveLength(1);
  });
});

describe("the dates", () => {
  const texts = (view: Partial<View>) =>
    layOut([PRO], [], view).ticks.flatMap(({ text }) => text ?? []);

  it("are Mondays, without the ones under the flag of today", () => {
    expect(texts({ day: MONDAY + 20 })).toEqual(
      expect.arrayContaining(["4 Jan", "11 Jan", "8 Feb", "15 Feb"]),
    );
    expect(texts({ day: MONDAY + 20 })).not.toContain("25 Jan");
    expect(layOut([PRO], []).flag.text).toBe("24 Jan");
  });

  it("are left out when an edge of the screen would cut them", () => {
    const seen = texts({ day: MONDAY + 20, room: 1_240 });
    expect(seen).toEqual(expect.arrayContaining(["11 Jan", "8 Mar"]));
    expect(seen).not.toContain("4 Jan");
    expect(seen).not.toContain("15 Mar");
  });

  it("are left out while they fade away, and are there again for a pull to the side", () => {
    expect(texts({ day: MONDAY + 20, room: 1_100 })).not.toContain("4 Jan");
    expect(texts({ day: MONDAY + 20, room: 1_000 })).toContain("4 Jan");
  });

  it("are fewer when the days are narrow", () => {
    const narrow = texts(scaleFor(300));
    expect(narrow.length).toBeLessThan(texts({}).length / 1.5);
  });
});

describe("the size", () => {
  it("keeps today at the same place on the screen", () => {
    for (const day of [0, 3.4, 20]) {
      const { left, today } = layOut([PRO], [], { day: MONDAY + day });
      expect(today - left).toBe(ROOM * 0.3);
    }
  });

  it("shows a late payment from its first day on the smallest phone", () => {
    const phone = scaleFor(212);
    const { flag, left, today } = layOut([PRO], [], { ...phone, room: 212 });
    expect(today - LATE_DAYS * phone.dayWidth - left).toBeGreaterThan(FADE);
    expect(flag.at - FLAG.width / 2 - left).toBeGreaterThan(FADE);
  });

  it("can fit all days", () => {
    const days: Days = { first: FIRST, last: MONDAY + 59, today: MONDAY, stretches: [], marks: [] };
    const chart = layOut([PRO], [], { ...scaleToFit(1_000, days), room: 1_000 });
    expect(chart.left).toBe(0);
    expect(scaleToFit(1_000, days).dayWidth).toBe(10);
  });
});
