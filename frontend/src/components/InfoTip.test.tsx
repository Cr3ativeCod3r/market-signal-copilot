import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GLOSSARY } from "../lib/glossary";
import { Field, InfoTip, TitleWithInfo } from "./InfoTip";

test("the i opens a plain-language note and Escape closes it", async () => {
  render(<InfoTip topic="badDay" />);
  const button = screen.getByRole("button", { name: 'What is "Bad-day loss"?' });
  expect(button).toHaveAttribute("aria-expanded", "false");

  await userEvent.click(button);

  const note = screen.getByRole("dialog", { name: "Bad-day loss" });
  expect(note).toHaveTextContent(GLOSSARY.badDay.what);
  expect(note).toHaveTextContent("How to read it:");
  expect(note).toHaveTextContent("Technical name: 1-day Value at Risk");
  expect(button).toHaveAttribute("aria-expanded", "true");

  await userEvent.keyboard("{Escape}");

  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(button).toHaveFocus();
});

test("a click elsewhere closes the note", async () => {
  render(
    <>
      <InfoTip topic="size" />
      <p>elsewhere</p>
    </>,
  );
  await userEvent.click(screen.getByRole("button"));
  expect(screen.getByRole("dialog")).toBeInTheDocument();

  await userEvent.click(screen.getByText("elsewhere"));

  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("the i stays out of heading and field names", () => {
  render(
    <>
      <TitleWithInfo topic="chart">Price chart</TitleWithInfo>
      <Field label="Stocks held" topic="topN">
        {(id) => <input id={id} />}
      </Field>
    </>,
  );

  expect(screen.getByRole("heading", { name: "Price chart" })).toBeInTheDocument();
  expect(screen.getByLabelText("Stocks held")).toBeInTheDocument();
});

test("every glossary entry says what it shows", () => {
  for (const entry of Object.values(GLOSSARY)) {
    expect(entry.term.length).toBeGreaterThan(0);
    expect(entry.what.length).toBeGreaterThan(20);
  }
});
