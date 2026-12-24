const CLICK_TOLERANCE_PX = 5;

export function useDrag(scroller: Readonly<{ value: HTMLElement | null }>) {
  let pulled = 0;

  return {
    begin: () => {
      pulled = 0;
    },
    pull: ({ buttons, movementX, pointerType }: PointerEvent) => {
      if (scroller.value && pointerType === "mouse" && buttons === 1) {
        scroller.value.scrollLeft -= movementX;
        pulled += Math.abs(movementX);
      }
    },
    end: (event: MouseEvent) => {
      if (pulled > CLICK_TOLERANCE_PX) {
        event.preventDefault();
        event.stopPropagation();
      }
    },
  };
}
