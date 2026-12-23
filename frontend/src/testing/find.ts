import { screen } from "@testing-library/dom";

export const heading = (name: string | RegExp) => screen.findByRole("heading", { level: 1, name });

export const button = (name: string | RegExp) => screen.findByRole("button", { name });

export const link = (name: string | RegExp) => screen.findByRole("link", { name });
