import { render, screen, within } from "@testing-library/react";
import { tickerSignal } from "../test/fixtures";
import { RiskPanel } from "./RiskPanel";

function value(label: string): string | null | undefined {
  const row = screen.getByText(label).closest(".ledger-row") as HTMLElement;
  return within(row).getByText((_, el) => el?.classList.contains("ledger-value") ?? false).textContent;
}

test("risk figures match the API response", () => {
  render(<RiskPanel facts={tickerSignal()} />);

  expect(value("Suggested weight")).toBe("0.0%");
  expect(value("Volatility forecast")).toBe("25.4%");
  expect(value("1-day VaR, 95%")).toBe("3.2%");
  expect(value("1-day CVaR")).toBe("4.6%");
  expect(value("ATR stop")).toBe("$260.64");
  expect(screen.getByText(/5.5% below the close/)).toBeInTheDocument();
});

test("an old signal says its risk describes that day", () => {
  render(<RiskPanel facts={tickerSignal()} />);

  expect(screen.getByRole("status")).toHaveTextContent("253 sessions have closed since");
  expect(screen.getByText(/Some inputs were missing/)).toBeInTheDocument();
});

test("a long signal explains its weight", () => {
  const facts = tickerSignal();
  facts.signal.direction = "long";
  facts.signal.signal_status = "fresh";
  facts.risk.weight = 0.0213;

  render(<RiskPanel facts={facts} />);

  expect(value("Suggested weight")).toBe("2.1%");
  expect(screen.getByText(/after volatility targeting/)).toBeInTheDocument();
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});
