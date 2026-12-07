/** Dashboard entry point: polls the read-only portfolio API and renders actual account data. */

import {
  getActivity,
  getAgentStatuses,
  getMarket,
  getPortfolio,
  getTrader,
  getTraders,
  type MarketInfo,
  type TraderDetail,
} from "./api";
import { ActivityView } from "./log";
import { TraderPanel } from "./panel";
import { TraderState } from "./state";
import { initTheme } from "./theme";

const DATA_POLL_MS = 6_000;
const MARKET_POLL_MS = 30_000;
const panelHost = document.getElementById("panels")!;
const states = new Map<string, TraderState>();
const panels = new Map<string, TraderPanel>();
const activity = new ActivityView(document.getElementById("activity-feed")!);
let polling = false;
let lastMarketPoll = 0;

initTheme(document.getElementById("btn-theme") as HTMLButtonElement);

function setConnection(state: "loading" | "connected" | "error", message: string): void {
  const badge = document.getElementById("api-connection")!;
  badge.dataset.state = state;
  badge.querySelector("span")!.textContent = message;
}

function setError(message: string | null): void {
  const banner = document.getElementById("global-error")!;
  banner.hidden = !message;
  banner.textContent = message ?? "";
}

function mountTraders(infos: Awaited<ReturnType<typeof getTraders>>): void {
  if (states.size > 0) return;
  panelHost.replaceChildren();
  for (const info of infos) {
    const state = new TraderState(info);
    const panel = new TraderPanel(state);
    states.set(info.name, state);
    panels.set(info.name, panel);
    panelHost.append(panel.root);
    panel.mount();
  }
  if (infos.length === 0) {
    const empty = document.createElement("div");
    empty.className = "loading-card";
    empty.textContent = "No traders are configured by the backend.";
    panelHost.append(empty);
  }
}

async function refreshMarket(): Promise<void> {
  const info: MarketInfo = await getMarket();
  lastMarketPoll = Date.now();
  const active = info.active_provider;
  const source = document.getElementById("market-source")!;
  const status = document.getElementById("market-status")!;
  const note = document.getElementById("market-note")!;
  const dot = document.getElementById("market-dot")!;
  dot.removeAttribute("data-provider");
  if (active) {
    dot.dataset.provider = active;
    source.textContent = active === "massive" ? "Massive live quotes" : "Simulated quotes";
  } else {
    source.textContent = info.configured_provider === "massive" ? "Massive configured · awaiting quote" : "Simulator · awaiting quote";
  }
  status.textContent = info.is_market_open === null
    ? "Market hours unavailable"
    : info.is_market_open ? "External market open" : "External market closed";
  note.textContent = info.fallback_reason ?? "All trades are simulated; no brokerage is connected.";
}

async function refreshRoster(): Promise<void> {
  if (states.size > 0) return;
  mountTraders(await getTraders());
}

async function refreshPanels(): Promise<void> {
  const traderErrors: string[] = [];
  const detailTasks = [...states].map(async ([name, state]) => {
    const panel = panels.get(name)!;
    try {
      const detail = await getTrader(name);
      state.recordDetail(detail);
      panel.update();
      return detail;
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      if (message.toLowerCase().includes("no persisted account exists")) {
        state.detail = null;
        panel.showEmpty("Waiting for the first account snapshot from this trader.");
        return null;
      }
      state.detail = null;
      traderErrors.push(`${name}: ${message}`);
      panel.showEmpty(`Trader data unavailable: ${message}`);
      return null;
    }
  });
  await Promise.all(detailTasks);
  const [portfolioResult, rosterResult, statusResult, activityResult] = await Promise.allSettled([
    getPortfolio(), getTraders(), getAgentStatuses(), getActivity(60),
  ]);

  if (portfolioResult.status === "fulfilled") renderPortfolio(portfolioResult.value);
  if (rosterResult.status === "fulfilled") {
    for (const info of rosterResult.value) {
      panels.get(info.name)?.setStatus(info.status);
    }
  }
  if (statusResult.status === "fulfilled") {
    for (const status of statusResult.value) {
      const statusDetail = status.detail ?? (status.status === "error" ? status.last_error : null);
      panels.get(status.name)?.setStatus(status.status, statusDetail);
    }
  }
  if (activityResult.status === "fulfilled") activity.render(activityResult.value);

  markLeader();
  renderReturns();
  renderAllocation();

  const failed = [portfolioResult, rosterResult, statusResult, activityResult]
    .filter((result) => result.status === "rejected");
  if (failed.length === 0 && traderErrors.length === 0) {
    setConnection("connected", "API connected");
    setError(null);
    document.getElementById("updated-at")!.textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } else {
    setConnection("error", "API data incomplete");
    const reason = failed.length > 0
      ? String(failed[0].reason)
      : traderErrors[0] ?? "One or more API requests failed.";
    setError(`Dashboard data is incomplete. Retrying automatically. ${reason}`);
  }
  if (Date.now() - lastMarketPoll >= MARKET_POLL_MS) {
    try { await refreshMarket(); } catch (error) {
      document.getElementById("market-status")!.textContent = "Market status unavailable";
      document.getElementById("market-note")!.textContent = error instanceof Error ? error.message : String(error);
    }
  }
}

function renderPortfolio(summary: Awaited<ReturnType<typeof getPortfolio>>): void {
  document.getElementById("kpi-value")!.textContent = formatOptionalMoney(summary.total_portfolio_value);
  const pnl = document.getElementById("kpi-pnl")!;
  pnl.textContent = summary.total_pnl === null ? "—" : formatSignedMoney(summary.total_pnl);
  if (summary.total_pnl === null) delete pnl.dataset.trend;
  else pnl.dataset.trend = summary.total_pnl >= 0 ? "up" : "down";
  const returns = document.getElementById("kpi-return")!;
  returns.textContent = summary.total_return_pct === null ? "—" : formatPercent(summary.total_return_pct);
  if (summary.total_return_pct === null) delete returns.dataset.trend;
  else returns.dataset.trend = summary.total_return_pct >= 0 ? "up" : "down";
  document.getElementById("kpi-cash")!.textContent = formatOptionalMoney(summary.available_cash);
  document.getElementById("kpi-agents")!.textContent = `${summary.active_agents} / ${summary.trader_count}`;
  document.getElementById("kpi-traders")!.textContent = `${summary.trader_count} configured · ${summary.accounts_with_data} with account data`;
  document.getElementById("kpi-accounts")!.textContent = `${summary.accounts_with_data} persisted trader accounts`;
}

function renderReturns(): void {
  const list = document.getElementById("returns-list")!;
  const rows = [...states.values()]
    .map((state) => state.detail)
    .filter((detail): detail is TraderDetail => detail !== null)
    .sort((a, b) => b.return_pct - a.return_pct);
  list.replaceChildren();
  if (rows.length === 0) {
    appendEmpty(list, "No saved trader portfolio data is available yet.");
    return;
  }
  rows.forEach((detail, index) => {
    const item = document.createElement("li");
    item.className = "return-row";
    const rank = document.createElement("span");
    rank.className = "return-rank";
    rank.textContent = String(index + 1).padStart(2, "0");
    const name = document.createElement("span");
    name.className = "return-name";
    name.textContent = detail.name;
    const value = document.createElement("span");
    value.className = "return-value";
    value.dataset.trend = detail.return_pct >= 0 ? "up" : "down";
    value.textContent = formatPercent(detail.return_pct);
    item.append(rank, name, value);
    list.append(item);
  });
}

function renderAllocation(): void {
  const host = document.getElementById("allocation-bars")!;
  const totals = new Map<string, { value: number; quantity: number }>();
  for (const state of states.values()) {
    for (const holding of state.detail?.holdings ?? []) {
      const current = totals.get(holding.symbol) ?? { value: 0, quantity: 0 };
      current.value += holding.market_value;
      current.quantity += holding.quantity;
      totals.set(holding.symbol, current);
    }
  }
  const entries = [...totals].sort((a, b) => b[1].value - a[1].value);
  host.replaceChildren();
  if (entries.length === 0) {
    appendEmpty(host, "No persisted holdings to distribute yet.");
    return;
  }
  const total = entries.reduce((sum, [, entry]) => sum + entry.value, 0);
  for (const [symbol, entry] of entries) {
    const share = total > 0 ? entry.value / total : 0;
    const row = document.createElement("div");
    row.className = "allocation-row";
    row.title = `${symbol}: ${entry.quantity.toLocaleString()} shares across persisted accounts`;
    const name = document.createElement("span");
    name.className = "allocation-symbol";
    name.textContent = symbol;
    const track = document.createElement("span");
    track.className = "allocation-track";
    const fill = document.createElement("span");
    fill.className = "allocation-fill";
    fill.style.width = `${share * 100}%`;
    track.append(fill);
    const value = document.createElement("span");
    value.className = "allocation-value";
    value.textContent = formatMoney(entry.value);
    const percent = document.createElement("span");
    percent.className = "allocation-pct";
    percent.textContent = formatPercent(share * 100);
    row.append(name, track, value, percent);
    host.append(row);
  }
}

function markLeader(): void {
  const available = [...states].filter(([, state]) => state.detail !== null);
  if (available.length === 0) {
    for (const panel of panels.values()) panel.setLeader(false);
    return;
  }
  const best = Math.max(...available.map(([, state]) => state.detail!.portfolio_value));
  const leaders = available.filter(([, state]) => state.detail!.portfolio_value === best);
  for (const [name, panel] of panels) panel.setLeader(leaders.length === 1 && leaders[0][0] === name);
}

function appendEmpty(host: HTMLElement, text: string): void {
  const empty = document.createElement("p");
  empty.className = "empty-copy";
  empty.textContent = text;
  host.append(empty);
}

function formatMoney(value: number): string {
  return value.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
}

function formatOptionalMoney(value: number | null): string {
  return value === null ? "—" : formatMoney(value);
}

function formatSignedMoney(value: number): string {
  return `${value >= 0 ? "+" : "−"}${formatMoney(Math.abs(value))}`;
}

function formatPercent(value: number): string {
  return `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(2)}%`;
}

async function poll(): Promise<void> {
  if (polling) return;
  polling = true;
  setConnection("loading", "Refreshing data");
  try {
    await refreshRoster();
    await refreshPanels();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    setConnection("error", "API unavailable");
    setError(`Could not load dashboard data. Retrying automatically. ${message}`);
  } finally {
    polling = false;
  }
}

void poll();
window.setInterval(() => void poll(), DATA_POLL_MS);
