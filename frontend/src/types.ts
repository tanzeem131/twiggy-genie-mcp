export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"] as const;
export const ALLERGENS = [
  "peanut",
  "tree_nut",
  "dairy",
  "gluten",
  "soy",
  "egg",
  "shellfish",
] as const;

export interface UserProfile {
  id: string;
  email: string;
  full_name?: string | null;
  diet: DietType;
  allergens: string[];
  city: string;
  address: string;
  lat: number;
  lng: number;
  default_budget: number;
}

export interface CartItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  is_safe: boolean;
}

export interface CartState {
  ok: boolean;
  cart_id?: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  is_open: boolean | null;
  items: CartItem[];
  item_count: number;
  subtotal_inr: number;
  delivery_fee_inr: number;
  tax_inr: number;
  total_inr: number;
  warnings: string[];
}

export interface OrderPreview {
  confirmation_id: string;
  expires_at: string;
  expires_in_seconds: number;
  restaurant_id: string;
  restaurant_name: string;
  items: Array<{
    dish_id: string;
    name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
  }>;
  subtotal_inr: number;
  delivery_fee_inr: number;
  tax_inr: number;
  total_inr: number;
  eta_minutes: number;
  distance_km: number;
  delivery_address: string;
  requires_high_value_confirm: boolean;
  budget_warning?: string | null;
  prompt_to_user?: string;
}

export interface OrderTimelineEvent {
  from_status: string | null;
  to_status: string;
  note?: string;
  timestamp?: string;
}

export interface OrderDetail {
  order_id: string;
  status: string;
  restaurant_id: string;
  restaurant_name: string;
  total_inr: number;
  eta_minutes: number;
  delivery_address?: string;
  placed_at?: string;
  items: Array<{ dish_id: string; name: string; quantity: number; line_total: number }>;
  timeline: OrderTimelineEvent[];
}

export interface ToolTrace {
  name: string;
  args: Record<string, unknown>;
  ok?: boolean;
  error_code?: string | null;
  latency_ms?: number;
  result?: Record<string, unknown>;
  pending?: boolean;
}

export interface ChatMsg {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolCalls?: ToolTrace[];
  preview?: OrderPreview;
  latencyMs?: number;
  costUsd?: number;
  streaming?: boolean;
}
