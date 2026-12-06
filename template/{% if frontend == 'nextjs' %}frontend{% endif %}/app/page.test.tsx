import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { siteName } from "@/lib/site";

import Home from "./page";

test("renders the site name as the page heading", () => {
  render(<Home />);

  expect(
    screen.getByRole("heading", { level: 1, name: siteName }),
  ).toBeInTheDocument();
});
