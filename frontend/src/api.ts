export type BotState = {
  status: string;
  mode: string;
  killed_reason: string | null;
};

export type Portfolio = {
  equity: number;
  cash: number;
  daily_pl: number;
};

export type Position = {
  symbol: string;
  quantity: number;
  market_value: number;
  avg_entry_price: number;
  captured_at: string;
};

export type History = {
  decisions: Array<{
    symbol: string;
    action: string;
    confidence: number;
    reason: string;
    approved: boolean;
    rejection_reason: string | null;
    created_at: string;
  }>;
  risk_events: Array<{
    event_type: string;
    message: string;
    severity: string;
    created_at: string;
  }>;
};

export class ApiClient {
  private csrfToken = "";

  csrf() {
    return this.csrfToken;
  }

  async request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const headers = new Headers(options.headers);
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (this.csrfToken && options.method && options.method !== "GET") {
      headers.set("X-CSRF-Token", this.csrfToken);
    }

    const response = await fetch(path, {
      ...options,
      headers,
      credentials: "include"
    });
    const csrf = response.headers.get("X-CSRF-Token");
    if (csrf) {
      this.csrfToken = csrf;
    }
    if (!response.ok) {
      const body = await response.text();
      throw new Error(body || `Request failed with status ${response.status}`);
    }
    return (await response.json()) as T;
  }

  login(username: string, password: string) {
    return this.request<{ totp_required: boolean }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password })
    });
  }

  verifyTotp(code: string) {
    return this.request<{ authenticated: boolean }>("/api/auth/totp/verify", {
      method: "POST",
      body: JSON.stringify({ code })
    });
  }

  logout() {
    return this.request<{ success: boolean }>("/api/auth/logout", { method: "POST" });
  }

  me() {
    return this.request<{ username: string; totp_verified: boolean }>("/api/me");
  }

  botState() {
    return this.request<BotState>("/api/bot-state");
  }

  portfolio() {
    return this.request<Portfolio>("/api/portfolio");
  }

  positions() {
    return this.request<Position[]>("/api/positions");
  }

  history() {
    return this.request<History>("/api/history");
  }

  market(symbol: string) {
    return this.request<{ symbol: string; prices: number[] }>(`/api/market?symbol=${encodeURIComponent(symbol)}`);
  }

  control(action: "pause" | "resume" | "kill" | "close-all") {
    return this.request<Record<string, unknown>>(`/api/controls/${action}`, { method: "POST" });
  }

  armLive(confirmation: string) {
    return this.request<{ mode: string; status: string }>("/api/live/arm", {
      method: "POST",
      body: JSON.stringify({ confirmation })
    });
  }
}
