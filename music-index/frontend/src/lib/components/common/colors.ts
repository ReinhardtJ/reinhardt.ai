import type { ChartColor } from "../../domain/quality";

// Literal class names, so Tailwind finds them.
export const DOT_CLASSES: Record<ChartColor, string> = {
  gray: "bg-zinc-500",
  lime: "bg-lime-300",
  purple: "bg-violet-400",
  blue: "bg-blue-400",
  orange: "bg-orange-300",
  teal: "bg-teal-300",
};

export const STROKE_CLASSES: Record<ChartColor, string> = {
  gray: "stroke-zinc-500",
  lime: "stroke-lime-300",
  purple: "stroke-violet-400",
  blue: "stroke-blue-400",
  orange: "stroke-orange-300",
  teal: "stroke-teal-300",
};
