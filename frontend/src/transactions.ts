/** Recent confirmed simulated executions for a single trader. */

import type { Transaction } from "./api";

const MAX_ROWS = 6;

export class TransactionsView {
  private readonly host: HTMLElement;

  constructor(host: HTMLElement) {
    this.host = host;
    host.classList.add("transactions");
  }

  render(transactions: Transaction[]): void {
    this.host.replaceChildren();
    if (transactions.length === 0) {
      const empty = document.createElement("p");
      empty.className = "empty-copy";
      empty.textContent = "No simulated executions yet.";
      this.host.append(empty);
      return;
    }
    for (const transaction of transactions.slice(-MAX_ROWS).reverse()) {
      const row = document.createElement("div");
      row.className = "transaction-row";
      row.title = transaction.rationale || "No trade rationale recorded";

      const side = document.createElement("span");
      side.className = "transaction-side";
      side.dataset.side = transaction.side;
      side.textContent = transaction.side.toUpperCase();

      const summary = document.createElement("span");
      summary.className = "transaction-summary";
      summary.textContent = `${transaction.quantity.toLocaleString()} ${transaction.symbol}`;

      const price = document.createElement("span");
      price.className = "transaction-price";
      price.textContent = formatMoney(transaction.price);

      const date = document.createElement("time");
      date.className = "transaction-date";
      date.textContent = dateOf(transaction.timestamp);
      date.dateTime = transaction.timestamp;

      const status = document.createElement("span");
      status.className = "transaction-status";
      status.textContent = transaction.status === "simulated_executed" ? "SIM" : transaction.status;
      status.title = "Confirmed local simulation execution; no brokerage order was sent.";

      row.append(side, summary, price, status, date);
      this.host.append(row);
    }
  }
}

function dateOf(stamp: string): string {
  const parsed = new Date(stamp.endsWith(" UTC") ? `${stamp.slice(0, -4)}Z` : stamp.replace(" ", "T"));
  return Number.isNaN(parsed.getTime())
    ? stamp
    : parsed.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function formatMoney(value: number): string {
  return value.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
