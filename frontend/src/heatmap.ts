// Holdings heatmap: one tile per symbol, size proportional to market value,
// colour by unrealised profit. Tiles flash green or red when the price ticks.

import type { Holding } from "./api";

const FLASH_MS = 600;

export class Heatmap {
  private host: HTMLElement;
  private tiles = new Map<string, HTMLElement>();

  constructor(host: HTMLElement) {
    this.host = host;
    host.classList.add("heatmap");
  }

  render(holdings: Holding[], priceDirections: Record<string, "up" | "down" | "same">): void {
    const symbols = new Set(holdings.map((h) => h.symbol));

    for (const [symbol, el] of this.tiles) {
      if (!symbols.has(symbol)) {
        el.remove();
        this.tiles.delete(symbol);
      }
    }

    if (holdings.length === 0) {
      this.host.dataset.empty = "true";
      return;
    }
    delete this.host.dataset.empty;

    const totalValue = holdings.reduce((s, h) => s + h.market_value, 0);

    for (const h of holdings) {
      const share = totalValue > 0 ? h.market_value / totalValue : 1 / holdings.length;
      let tile = this.tiles.get(h.symbol);
      if (!tile) {
        tile = this.createTile(h.symbol);
        this.host.append(tile);
        this.tiles.set(h.symbol, tile);
      }
      tile.style.flexGrow = String(Math.max(0.05, share));
      tile.dataset.pnl = h.unrealized_pnl === null ? "unknown" : h.unrealized_pnl >= 0 ? "up" : "down";
      const unrealized = h.unrealized_pnl === null ? "P&L n/a" : formatSignedMoney(h.unrealized_pnl);
      tile.querySelector(".heatmap-value")!.textContent = `${h.quantity.toLocaleString()} sh · ${formatMoney(h.market_value)} · ${unrealized}`;
      const averageCost = h.average_cost === null ? "unavailable" : formatMoney(h.average_cost);
      tile.title = `${h.symbol}: ${h.quantity.toLocaleString()} shares · ${formatMoney(h.price)} last quote · ${averageCost} avg cost · ${unrealized} unrealized`;

      const dir = priceDirections[h.symbol];
      if (dir === "up" || dir === "down") flash(tile, dir);
    }
  }

  private createTile(symbol: string): HTMLElement {
    const tile = document.createElement("div");
    tile.className = "heatmap-tile";
    const ticker = document.createElement("span");
    ticker.className = "heatmap-ticker";
    ticker.textContent = symbol;
    const value = document.createElement("span");
    value.className = "heatmap-value";
    tile.append(ticker, value);
    return tile;
  }
}

function flash(tile: HTMLElement, dir: "up" | "down"): void {
  tile.classList.remove("flash-up", "flash-down");
  // Force reflow so the animation restarts when the direction repeats.
  void tile.offsetWidth;
  tile.classList.add(dir === "up" ? "flash-up" : "flash-down");
  setTimeout(() => tile.classList.remove("flash-up", "flash-down"), FLASH_MS);
}

function formatMoney(n: number): string {
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `$${(n / 1_000).toFixed(1)}k`;
  return `$${n.toFixed(0)}`;
}

function formatSignedMoney(n: number): string {
  const sign = n >= 0 ? "+" : "−";
  return `${sign}${formatMoney(Math.abs(n))}`;
}
