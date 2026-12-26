import type {
  CartState,
  DietType,
  OrderDetail,
  OrderPreview,
  UserProfile,
} from "./types";

const TOKEN_KEY = "twiggy_access_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(path, { ...init, headers });
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const errObj = data as { detail?: string | { message?: string } };
    const msg =
      typeof errObj?.detail === "string"
        ? errObj.detail
        : errObj?.detail?.message || `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export async function loginUser(email: string, password: string) {
  return apiFetch<{ access_token: string; refresh_token: string; user: UserProfile }>(
    "/api/auth/login",
    { method: "POST", body: JSON.stringify({ email, password }) }
  );
}

export async function signupUser(payload: {
  email: string;
  password: string;
  full_name?: string;
  diet?: DietType;
  allergens?: string[];
  city?: string;
  address?: string;
  default_budget?: number;
}) {
  return apiFetch<{ access_token: string; refresh_token: string; user: UserProfile }>(
    "/api/auth/signup",
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export async function fetchProfile() {
  return apiFetch<UserProfile>("/api/profile");
}

export async function updateProfile(payload: Partial<UserProfile>) {
  return apiFetch<UserProfile>("/api/profile", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function fetchCart() {
  return apiFetch<CartState>("/api/cart");
}

export async function updateCartQty(dishId: string, quantity: number) {
  return apiFetch<CartState>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: "PATCH",
    body: JSON.stringify({ quantity }),
  });
}

export async function clearCart() {
  return apiFetch<CartState>("/api/cart", { method: "DELETE" });
}

export async function createOrderPreview() {
  return apiFetch<OrderPreview & { ok: boolean }>("/api/orders/preview", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function placeOrder(confirmationId: string, confirmHighValue = false) {
  return apiFetch<{ ok: boolean; order_id: string; status: string; total_inr: number; eta_minutes: number }>(
    "/api/orders",
    {
      method: "POST",
      body: JSON.stringify({
        confirmation_id: confirmationId,
        confirm_high_value: confirmHighValue,
      }),
    }
  );
}

export async function fetchOrders() {
  return apiFetch<{
    orders: Array<{
      order_id: string;
      restaurant_id: string;
      status: string;
      total_inr: number;
      eta_minutes: number;
      placed_at: string;
    }>;
  }>("/api/orders");
}

export async function fetchOrderDetail(orderId: string) {
  return apiFetch<OrderDetail & { ok: boolean }>(`/api/orders/${encodeURIComponent(orderId)}`);
}

export async function cancelOrder(orderId: string, reason = "Cancelled from web UI") {
  return apiFetch<{ ok: boolean; status: string }>(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** Parse Server-Sent Events from a fetch POST/GET response stream. */
async function readSSE(
  url: string,
  options: RequestInit,
  onEvent: (eventName: string, data: Record<string, unknown>) => void,
  signal?: AbortSignal
) {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    Accept: "text/event-stream",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(url, { ...options, headers, signal });
  if (!res.ok || !res.body) {
    throw new Error(`Stream failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith(":")) continue;
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
      }
      if (!dataLines.length) continue;
      try {
        onEvent(eventName, JSON.parse(dataLines.join("\n")));
      } catch {
        // Ignore malformed ping/data lines
      }
    }
  }
}

export async function streamChat(
  message: string,
  sessionId: string | null,
  onEvent: (eventName: string, data: Record<string, unknown>) => void,
  signal?: AbortSignal
) {
  return readSSE(
    "/api/chat/stream",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sessionId ? { message, session_id: sessionId } : { message }),
    },
    onEvent,
    signal
  );
}

export async function streamOrderEvents(
  orderId: string,
  onEvent: (eventName: string, data: Record<string, unknown>) => void,
  signal?: AbortSignal
) {
  return readSSE(`/api/orders/${encodeURIComponent(orderId)}/stream`, { method: "GET" }, onEvent, signal);
}
