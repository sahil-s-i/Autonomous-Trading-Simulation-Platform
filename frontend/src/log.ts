/** Recent persisted agent and account activity timeline. */

import type { ActivityRow } from "./api";

export class ActivityView {
  private readonly host: HTMLElement;

  constructor(host: HTMLElement) {
    this.host = host;
  }

  render(rows: ActivityRow[]): void {
    this.host.replaceChildren();
    if (rows.length === 0) {
      const empty = document.createElement("p");
      empty.className = "empty-copy activity-empty";
      empty.textContent = "No persisted activity is available yet.";
      this.host.append(empty);
      return;
    }
    for (const event of [...rows].reverse()) {
      const row = document.createElement("article");
      row.className = "activity-row";
      const marker = document.createElement("span");
      marker.className = "activity-marker";
      marker.style.backgroundColor = event.color;

      const content = document.createElement("div");
      content.className = "activity-content";
      const heading = document.createElement("div");
      heading.className = "activity-heading";
      const trader = document.createElement("strong");
      trader.textContent = event.trader;
      const kind = document.createElement("span");
      kind.textContent = event.type;
      const time = document.createElement("time");
      time.textContent = timeOf(event.datetime);
      heading.append(trader, kind, time);
      const message = document.createElement("p");
      message.textContent = event.message;
      content.append(heading, message);
      row.append(marker, content);
      this.host.append(row);
    }
  }
}

function timeOf(stamp: string): string {
  const parsed = new Date(stamp.includes("T") ? stamp : `${stamp.replace(" ", "T")}Z`);
  return Number.isNaN(parsed.getTime())
    ? stamp
    : parsed.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
