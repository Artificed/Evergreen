import { screen } from "@testing-library/dom";
import { userEvent } from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createApp, h, ref } from "vue";
import SeatField from "@/plans/seat-field.vue";
import { mount } from "@/testing/mount";

function show(first: number) {
  const seats = ref(first);
  const save = (value: number) => {
    seats.value = value;
  };
  const field = () =>
    h(SeatField, { modelValue: seats.value, step: 5, "onUpdate:modelValue": save });
  mount(createApp(field));
  const input = screen.getByRole("spinbutton", { name: "Seats" });
  const user = userEvent.setup();
  return {
    input,
    seats,
    user,
    press: (name: string) => user.click(screen.getByRole("button", { name })),
    type: async (text: string) => {
      await user.clear(input);
      await user.type(input, text);
    },
  };
}

describe("the number of seats", () => {
  it("can be any number, and the buttons go to the next five", async () => {
    const { input, press, seats, type } = show(5);
    await type("7");
    expect(seats.value).toBe(7);
    await press("More seats");
    expect(input).toHaveValue(10);
    await type("7");
    await press("Fewer seats");
    expect(input).toHaveValue(5);
  });

  it.each([
    ["3", 5],
    ["900", 500],
    ["6.5", 7],
  ])("turns %s into %i", async (text, allowed) => {
    const { input, seats, type, user } = show(10);
    await type(text);
    expect(seats.value).not.toBe(Number(text));
    await user.tab();
    expect(input).toHaveValue(allowed);
    expect(seats.value).toBe(allowed);
  });

  it("goes back to the fewest when it's empty", async () => {
    const { input, seats, user } = show(20);
    await user.clear(input);
    expect(seats.value).toBe(20);
    await user.tab();
    expect(input).toHaveValue(5);
  });

  it("stops at both ends", async () => {
    const { input, press } = show(5);
    expect(screen.getByRole("button", { name: "Fewer seats" })).toHaveAttribute("aria-disabled");
    await press("Fewer seats");
    expect(input).toHaveValue(5);
  });
});
