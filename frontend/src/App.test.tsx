import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes, createQueryClient } from "./App";
import { ProblemError } from "./api/client";
import { ProblemNotice } from "./components/States";

function renderApp(route = "/watchlists") {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[route]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("the shell has navigation and the disclaimer on every screen", async () => {
  renderApp();

  const nav = screen.getByRole("navigation", { name: "Main" });
  expect(within(nav).getByRole("link", { name: "Watchlists" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByText(/Not investment advice/)).toBeInTheDocument();

  await userEvent.click(within(nav).getByRole("link", { name: "Data quality" }));
  expect(screen.getByRole("heading", { name: "Data quality" })).toBeInTheDocument();
});

test("an unknown route says so", () => {
  renderApp("/nope");

  expect(screen.getByRole("heading", { name: "No such page" })).toBeInTheDocument();
});

test("problem details are shown as the API sent them", () => {
  const error = new ProblemError(
    { title: "Service Unavailable", status: 503, detail: "The explanation model is busy." },
    20,
  );

  render(<ProblemNotice error={error} />);

  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent("Service Unavailable");
  expect(alert).toHaveTextContent("The explanation model is busy.");
  expect(alert).toHaveTextContent("Try again in 20 seconds.");
});

test("validation errors list each field", () => {
  const error = new ProblemError({
    title: "Unprocessable Content",
    status: 422,
    errors: [{ loc: ["body", "top_n"], msg: "Input should be less than or equal to 50" }],
  });

  render(<ProblemNotice error={error} />);

  expect(screen.getByRole("alert")).toHaveTextContent("top_n: Input should be less than or equal to 50");
});
