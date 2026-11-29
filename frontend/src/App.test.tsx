import { render, screen } from "@testing-library/react";
import { App } from "./App";

test("renders the app with its disclaimer", () => {
  render(<App />);

  expect(screen.getByRole("heading", { name: "Market Signal Copilot" })).toBeInTheDocument();
  expect(screen.getByText(/Not investment advice/)).toBeInTheDocument();
});
