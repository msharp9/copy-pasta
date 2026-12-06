import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { siteName } from "@/lib/site";

import App from "./App";

test("renders the site name as the page heading", () => {
  render(<App />);

  expect(
    screen.getByRole("heading", { level: 1, name: siteName }),
  ).toBeInTheDocument();
});
