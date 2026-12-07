/** Portfolio card for one configured autonomous trader. */

import type { Transaction } from "./api";
import { PortfolioChart } from "./chart";
import { Heatmap } from "./heatmap";
import { TransactionsView } from "./transactions";
import type { TraderState } from "./state";

export class TraderPanel {
  readonly root: HTMLElement;
  private readonly state: TraderState;
  private chart: PortfolioChart | null = null;
  private readonly heatmap: Heatmap;
  private readonly transactions: TransactionsView;
  private readonly valueEl: HTMLElement;
  private readonly pnlEl: HTMLElement;
  private readonly returnEl: HTMLElement;
  private readonly strategyEl: HTMLElement;
  private readonly balanceEl: HTMLElement;
  private readonly holdingsEl: HTMLElement;
  private readonly statusEl: HTMLElement;
  private readonly emptyEl: HTMLElement;

  constructor(state: TraderState) {
    this.state = state;
    this.root = document.createElement("article");
    this.root.className = "trader-card";
    this.root.innerHTML = `
      <header class="trader-head">
        <div class="trader-identity">
          <span class="trader-eyebrow"></span>
          <h2 class="trader-name"></h2>
          <span class="trader-model"></span>
        </div>
        <span class="agent-status" role="status"></span>
      </header>
      <p class="trader-strategy"></p>
      <div class="trader-metrics">
        <div class="trader-value-block">
          <span class="metric-label">Portfolio value</span>
          <span class="trader-value">—</span>
        </div>
        <div class="trader-metric">
          <span class="metric-label">Net P&amp;L</span>
          <span class="trader-pnl">—</span>
        </div>
        <div class="trader-metric">
          <span class="metric-label">Return</span>
          <span class="trader-return">—</span>
        </div>
        <div class="trader-metric">
          <span class="metric-label">Available cash</span>
          <span class="trader-balance">—</span>
        </div>
        <div class="trader-metric">
          <span class="metric-label">Positions</span>
          <span class="trader-holdings-count">—</span>
        </div>
      </div>
      <div class="chart-heading"><span>Portfolio history</span><span>Stored snapshots + live observations</span></div>
      <div class="trader-chart" aria-label="Portfolio performance chart"></div>
      <div class="trader-lower">
        <section class="card-section">
          <div class="section-heading"><h3>Positions</h3><span>Market value</span></div>
          <div class="panel-heatmap"></div>
        </section>
        <section class="card-section">
          <div class="section-heading"><h3>Recent executions</h3><span>Simulated</span></div>
          <div class="panel-transactions"></div>
        </section>
      </div>
      <p class="trader-empty" hidden></p>
    `;
    this.root.querySelector(".trader-eyebrow")!.textContent = `${state.info.lastname} approach`;
    this.root.querySelector(".trader-name")!.textContent = state.info.name;
    this.root.querySelector(".trader-model")!.textContent = state.info.model_name;
    this.valueEl = this.root.querySelector(".trader-value")!;
    this.pnlEl = this.root.querySelector(".trader-pnl")!;
    this.returnEl = this.root.querySelector(".trader-return")!;
    this.strategyEl = this.root.querySelector(".trader-strategy")!;
    this.balanceEl = this.root.querySelector(".trader-balance")!;
    this.holdingsEl = this.root.querySelector(".trader-holdings-count")!;
    this.statusEl = this.root.querySelector(".agent-status")!;
    this.emptyEl = this.root.querySelector(".trader-empty")!;
    this.heatmap = new Heatmap(this.root.querySelector(".panel-heatmap")!);
    this.transactions = new TransactionsView(this.root.querySelector(".panel-transactions")!);
    this.setStatus(state.info.status);
    if (!state.info.account_exists) this.showEmpty("Waiting for the first account snapshot from this trader.");
  }

  mount(): void {
    if (this.chart) return;
    this.chart = new PortfolioChart(this.root.querySelector(".trader-chart") as HTMLElement);
  }

  update(): void {
    const detail = this.state.detail;
    if (detail) {
      this.emptyEl.hidden = true;
      this.root.classList.remove("is-empty");
      this.valueEl.textContent = formatMoney(detail.portfolio_value);
      this.pnlEl.textContent = formatSignedMoney(detail.pnl);
      this.returnEl.textContent = formatPercent(detail.return_pct);
      const trend = detail.pnl >= 0 ? "up" : "down";
      this.pnlEl.dataset.trend = trend;
      this.returnEl.dataset.trend = trend;
      this.balanceEl.textContent = formatMoney(detail.balance);
      this.holdingsEl.textContent = String(detail.holdings_count);
      this.strategyEl.textContent = detail.strategy.trim() || "No strategy has been set.";
      this.strategyEl.title = detail.strategy;
      this.heatmap.render(detail.holdings, this.state.priceDirections());
      this.state.rememberPrices();
      this.transactions.render(detail.transactions);
    }
    this.chart?.update(this.state.chart);
  }

  updateTransactions(items: Transaction[]): void {
    this.transactions.render(items);
  }

  setStatus(status: string, detail?: string | null): void {
    this.statusEl.dataset.status = status;
    this.statusEl.textContent = status.replaceAll("_", " ");
    this.statusEl.title = detail ?? status.replaceAll("_", " ");
  }

  showEmpty(message: string): void {
    this.valueEl.textContent = "—";
    this.pnlEl.textContent = "—";
    this.returnEl.textContent = "—";
    delete this.pnlEl.dataset.trend;
    delete this.returnEl.dataset.trend;
    this.balanceEl.textContent = "—";
    this.holdingsEl.textContent = "—";
    this.heatmap.render([], {});
    this.transactions.render([]);
    this.emptyEl.textContent = message;
    this.emptyEl.hidden = false;
    this.root.classList.add("is-empty");
  }

  setLeader(isLeader: boolean): void {
    this.root.dataset.leader = String(isLeader);
  }
}

function formatMoney(value: number): string {
  return value.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
}

function formatSignedMoney(value: number): string {
  const sign = value >= 0 ? "+" : "−";
  return `${sign}${formatMoney(Math.abs(value))}`;
}

function formatPercent(value: number): string {
  return `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}%`;
}
