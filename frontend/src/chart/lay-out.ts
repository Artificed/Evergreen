import { type Days, type Level, type Mark, type Stretch, stretchOn, toDate } from "@/chart/days";
import { formatShortDay } from "@/lib/format";

export const LEVELS: readonly Level[] = ["team", "pro", "free", "read_only"];

const TOP = 56;
const GAP = 48;
const UNDER = 16;
const AXIS = 34;
const ROW = 24;
const ABOVE_LINE = 8;
const BESIDE = 10;
const NOW = 0.6;
const TEXT_ROOM = 6;
const FADE = 28;
const TICK_ROOM = 62;
const TICK_TEXT = 46;

export const topOf = (level: Level) => TOP + LEVELS.indexOf(level) * GAP;
export const BOTTOM = topOf("read_only") + UNDER;
export const HEIGHT = BOTTOM + AXIS;
export const FLAG = { width: 58, height: 25 };

export type WidthOf = (text: string, isStrong: boolean) => number;
export type Scale = { dayWidth: number; share: number | null };
export type View = Scale & { day: number; room: number; widthOf: WidthOf };

type Box = { left: number; right: number; top: number; bottom: number };

export type Line = { from: number; late: boolean; path: string; area: string };
export type Note = Box & { text: string };
export type Tick = { at: number; text: string | null };
export type PlacedMark = { mark: Mark; at: number; line: number; label: Box | null };
export type Chart = {
  width: number;
  left: number;
  today: number;
  flag: { at: number; text: string };
  lines: Line[];
  notes: Note[];
  ticks: Tick[];
  marks: PlacedMark[];
};

const NARROW: Scale = { dayWidth: 7, share: 0.4 };
const WIDE: Scale = { dayWidth: 17, share: 0.3 };
const WIDE_FROM = 570;

export const scaleFor = (room: number) => (room < WIDE_FROM ? NARROW : WIDE);

export const scaleToFit = (room: number, { first, last }: Days): Scale => ({
  dayWidth: room / (last - first + 1),
  share: null,
});

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(value, max));

const meets = (one: Box, other: Box) =>
  one.left < other.right + BESIDE &&
  other.left < one.right + BESIDE &&
  one.top < other.bottom &&
  other.top < one.bottom;

const isFree = (box: Box, taken: readonly Box[]) => !taken.some((other) => meets(box, other));

type XOf = (day: number) => number;

function drawLines(stretches: readonly Stretch[], xOf: XOf): Line[] {
  return stretches.map(({ from, days, level, late }, index) => {
    const [start, end] = [xOf(from), xOf(from + days)];
    const top = topOf(level);
    const before = stretches[index - 1];
    return {
      from,
      late,
      path: `M${start} ${before ? `${topOf(before.level)}V` : ""}${top}H${end}`,
      area: `M${start} ${top}H${end}V${BOTTOM}H${start}Z`,
    };
  });
}

function boxesAround(stretches: readonly Stretch[], xOf: XOf): Box[] {
  return stretches.flatMap(({ from, days, level }, index) => {
    const [left, top] = [xOf(from), topOf(level)];
    const before = topOf(stretches[index - 1]?.level ?? level);
    return [
      { left, right: xOf(from + days), top, bottom: top + 1 },
      { left, right: left, top: Math.min(before, top), bottom: Math.max(before, top) },
    ];
  });
}

function placeNotes(stretches: readonly Stretch[], xOf: XOf, today: number, widthOf: WidthOf) {
  return stretches.flatMap(({ from, days, level, note }): Note[] => {
    const start = xOf(from);
    const isReadOnly = level === "read_only";
    if (!note || (isReadOnly && start <= today)) {
      return [];
    }
    const width = widthOf(note, false);
    const usual = Math.max(start, 0) + 9;
    const isCrossed = today > usual - TEXT_ROOM && today < usual + width + TEXT_ROOM;
    const left = isCrossed ? today + 8 : usual;
    if (left + width + TEXT_ROOM > xOf(from + days)) {
      return [];
    }
    const base = topOf(level) + (isReadOnly ? -9 : 21);
    return [{ left, right: left + width, top: base - 13, bottom: base + 4, text: note }];
  });
}

type Sight = { edge: number; from: number; to: number; today: number };

function placeTicks(days: Days, dayWidth: number, xOf: XOf, flag: number, sight: Sight): Tick[] {
  const { first, last } = days;
  const every = 7 * Math.max(1, Math.ceil(TICK_ROOM / (7 * dayWidth)));
  return Array.from({ length: last - first + 1 }, (_, index) => first + index)
    .filter((day) => (day + 3) % every === 0)
    .map((day) => {
      const at = xOf(day);
      const ends = at + TICK_TEXT;
      const isNearFlag = Math.abs(at + TICK_TEXT / 2 - flag) < (FLAG.width + TICK_TEXT) / 2 + 5;
      const isFading = at < sight.from && ends > sight.edge;
      const isCut = (at < sight.to && ends > sight.to) || ends > xOf(last + 1);
      const isSeen = !isNearFlag && !isFading && !isCut;
      return { at, text: isSeen ? formatShortDay(toDate(day)) : null };
    });
}

type Spot = { mark: Mark; at: number; line: number; width: number };

function findTurned(spots: readonly Spot[], { edge, from, today }: Sight): Spot[] {
  const past = spots.filter(({ at }) => at < today);
  const lastFree = past.findLastIndex(({ at, width }, index) => {
    const next = past[index + 1]?.at ?? today;
    return at - 4 + width <= next - TEXT_ROOM;
  });
  const turned = past.slice(lastFree + 1);
  return turned.every(({ at, width }) => at - width >= (edge + from) / 2) ? turned : [];
}

function placeLabel(spot: Spot, isTurned: boolean, sight: Sight, taken: Box[][]) {
  const { at, line, width } = spot;
  const ends = at - 4 + width;
  const isCut = at <= sight.to && ends > sight.to;
  const isLeaving = at < sight.from && ends > sight.from;
  const limit = isTurned ? sight.today - TEXT_ROOM : sight.to;
  const sides =
    isTurned || isCut || isLeaving
      ? [Math.min(at + 4, limit) - width, at - BESIDE - 1 - width]
      : [at - 4, at + BESIDE + 1];
  const places = Array.from({ length: Math.floor((line - ABOVE_LINE) / ROW) }, (_, row) => {
    const bottom = line - ABOVE_LINE - row * ROW;
    return sides.map((left) => ({ left, right: left + width, top: bottom - ROW, bottom }));
  }).flat();
  return places.find((box) => taken.every((boxes) => isFree(box, boxes)));
}

function placeLabels(spots: Spot[], turned: Spot[], sight: Sight, drawn: Box[]): Map<Spot, Box> {
  const labels = new Map<Spot, Box>();
  const taken: Box[] = [];
  const others = spots.filter((spot) => !turned.includes(spot));
  for (const spot of [...others.toReversed(), ...turned]) {
    const place = (...boxes: Box[][]) => placeLabel(spot, turned.includes(spot), sight, boxes);
    const label = place(taken, drawn) ?? place(taken);
    if (label) {
      labels.set(spot, label);
      taken.push(label, { left: spot.at, right: spot.at, top: label.bottom, bottom: spot.line });
    }
  }
  return turned.every((spot) => labels.has(spot)) ? labels : placeLabels(spots, [], sight, drawn);
}

export function layOutChart(days: Days, view: View): Chart {
  const { first, last, marks, stretches } = days;
  const { day, dayWidth, room, share, widthOf } = view;
  const xOf = (each: number) => (each - first) * dayWidth;
  const width = xOf(last + 1);
  const today = Math.round(xOf(day + NOW));
  const left = share === null ? 0 : today - Math.round(room * share);
  const sight = {
    edge: left,
    from: share === null ? 0 : left + FADE,
    to: left + room,
    today: xOf(days.today + NOW),
  };
  const flag = clamp(today, FLAG.width / 2, width - FLAG.width / 2);
  const notes = placeNotes(stretches, xOf, today, widthOf);
  const drawn = [...boxesAround(stretches, xOf), ...notes];
  const spots = marks
    .filter((mark) => mark.planned || mark.day <= day + NOW)
    .map((mark) => ({
      mark,
      at: xOf(mark.day),
      line: topOf(stretchOn(mark.day, stretches)?.level ?? "free"),
      width: widthOf(mark.label, mark.tone === "bad"),
    }));
  const labels = placeLabels(spots, findTurned(spots, sight), sight, drawn);

  return {
    width,
    left,
    today,
    flag: { at: flag, text: formatShortDay(toDate(Math.floor(day))) },
    lines: drawLines(stretches, xOf),
    notes,
    ticks: placeTicks(days, dayWidth, xOf, flag, sight),
    marks: spots.map((spot) => ({ ...spot, label: labels.get(spot) ?? null })),
  };
}
