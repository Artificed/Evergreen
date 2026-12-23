import { shallowRef } from "vue";

const pen = document.createElement("canvas").getContext("2d");
const widths = shallowRef(new Map<string, number>());

document.fonts.addEventListener("loadingdone", () => {
  widths.value = new Map();
});

export function widthOf(text: string, isStrong: boolean): number {
  const known = widths.value;
  const key = `${isStrong ? 600 : 400} ${text}`;
  const width = known.get(key);
  if (width !== undefined || !pen) {
    return width ?? 0;
  }
  pen.font = `${isStrong ? 600 : 400} 14px ${getComputedStyle(document.body).fontFamily}`;
  const measured = pen.measureText(text).width;
  known.set(key, measured);
  return measured;
}
