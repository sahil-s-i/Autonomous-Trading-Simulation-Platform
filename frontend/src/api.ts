/** Typed client for the simulator's read-only FastAPI endpoints. */

export interface TraderInfo {
  name: string;
  lastname: string;
  model_name: string;
  account_exists: boolean;
  status: string;
}

export interface Holding {
  symbol: string;
  quantity: number;
  price: number;
  market_value: number;
  average_cost: number | null;
  cost_basis: number | null;
  unrealized_pnl: number | null;
}

export interface Transaction {
  trader: string;
  symbol: string;
  side: "buy" | "sell";
  quantity: number;
  price: number;
  timestamp: string;
  rationale: string;
  status: string;
}

export interface TimePoint {
  datetime: string;
  value: number;
}

export interface TraderDetail extends TraderInfo {
  balance: number;
  strategy: string;
  portfolio_value: number;
  pnl: number;
  return_pct: number;
  holdings_count: number;
  holdings: Holding[];
  transactions: Transaction[];
  time_series: TimePoint[];
}

export interface ActivityRow {
  trader: string;
  datetime: string;
  type: string;
  message: string;
  color: string;
}

export interface PortfolioSummary {
  trader_count: number;
  accounts_with_data: number;
  active_agents: number;
  total_portfolio_value: number | null;
  available_cash: number | null;
  total_pnl: number | null;
  total_return_pct: number | null;
  data_source: "massive" | "simulator" | null;
}

export interface MarketInfo {
  configured_provider: "massive" | "simulator";
  active_provider: "massive" | "simulator" | null;
  fallback_reason: string | null;
  is_market_open: boolean | null;
  execution_mode: "simulated_only";
}

export interface AgentStatus {
  name: string;
  status: string;
  detail: string | null;
  last_started_at: string | null;
  last_completed_at: string | null;
  last_error: string | null;
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: string };
      detail = body.detail ?? detail;
    } catch {
      // Keep the HTTP status when an upstream error did not return JSON.
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export const getTraders = (): Promise<TraderInfo[]> => get("/api/traders");
export const getTrader = (name: string): Promise<TraderDetail> =>
  get(`/api/traders/${encodeURIComponent(name)}`);
export const getActivity = (lastN = 50): Promise<ActivityRow[]> =>
  get(`/api/activity?last_n=${lastN}`);
export const getMarket = (): Promise<MarketInfo> => get("/api/market");
export const getPortfolio = (): Promise<PortfolioSummary> => get("/api/portfolio");
export const getAgentStatuses = (): Promise<AgentStatus[]> => get("/api/agents/status");
