const SHAPE =
  "inline-flex cursor-pointer select-none items-center justify-center rounded-button border border-ink text-center font-semibold leading-tight no-underline transition-colors aria-disabled:cursor-default aria-disabled:border-rule aria-disabled:text-soft";

const LOOKS = {
  solid:
    "bg-ink text-paper hover:border-pressed hover:bg-pressed aria-disabled:border-rule aria-disabled:bg-rule",
  plain: "bg-paper text-ink hover:bg-wash aria-disabled:bg-paper",
} as const;

const SIZES = {
  normal: "min-h-11 px-4 py-2 text-small",
  small: "min-h-9 px-3 py-1.5 text-small",
  large: "min-h-13.5 px-6 py-2.5 text-lead",
} as const;

export type ButtonStyle = { look?: keyof typeof LOOKS; size?: keyof typeof SIZES };

export const buttonStyle = ({ look = "solid", size = "normal" }: ButtonStyle = {}) =>
  `${SHAPE} ${LOOKS[look]} ${SIZES[size]}`;
