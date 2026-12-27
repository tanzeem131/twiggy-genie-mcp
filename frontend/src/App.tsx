import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Flame,
  LogOut,
  MapPin,
  MessageSquarePlus,
  Mic,
  MicOff,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  Volume2,
  VolumeX,
  Wallet,
} from "lucide-react";
import {
  cancelOrder,
  clearCart,
  createOrderPreview,
  fetchCart,
  fetchOrderDetail,
  fetchOrders,
  fetchProfile,
  getStoredToken,
  placeOrder,
  setStoredToken,
  streamChat,
  streamOrderEvents,
  updateCartQty,
} from "./api";
import { AuthScreen } from "./components/AuthScreen";
import { CartAndOrdersPanel } from "./components/CartAndOrdersPanel";
import { MessageText } from "./components/MessageText";
import { OrderPreviewCard } from "./components/OrderPreviewCard";
import { ProfileModal } from "./components/ProfileModal";
import { ToolCallTrace } from "./components/ToolCallTrace";
import type {
  CartState,
  ChatMsg,
  OrderDetail,
  OrderPreview,
  ToolTrace,
  UserProfile,
} from "./types";

const QUICK_PROMPTS = [
  "Order something spicy under ₹300 that arrives in 30 mins",
  "Kuch teekha veg ₹300 ke andar, 30 min mein",
  "Suggest something for the weather & time right now",
  "Order my usual",
];

// Minimal browser Web Speech API typing (zero external packages)
interface SpeechRecResultEvent {
  results: ArrayLike<{ 0: { transcript: string }; isFinal?: boolean }>;
}
interface BrowserSpeechRecognition {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: SpeechRecResultEvent) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}
type SpeechRecCtor = new () => BrowserSpeechRecognition;

function getSpeechRecCtor(): SpeechRecCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecCtor;
    webkitSpeechRecognition?: SpeechRecCtor;
  };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

function stripMarkdownForSpeech(text: string): string {
  return text
    .replace(/\*\*(.*?)\*\*/g, "$1")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/^#+\s*/gm, "")
    .replace(/[•|*_~]/g, " ")
    .replace(/\s{2,}/g, " ")
    .trim();
}

const STATUS_CHAT_COPY: Record<string, string> = {
  PLACED: "Order received by the restaurant.",
  ACCEPTED: "Restaurant accepted your order!",
  PREPARING: "Kitchen is preparing your food now.",
  OUT_FOR_DELIVERY: "Delivery partner is on the way!",
  DELIVERED: "Delivered — enjoy your meal!",
  CANCELLED: "Order has been cancelled.",
};

const DIET_BADGE: Record<string, { label: string; cls: string }> = {
  veg: { label: "Veg", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  jain: { label: "Jain", cls: "bg-amber-50 text-amber-700 border-amber-200" },
  eggetarian: { label: "Egg", cls: "bg-yellow-50 text-yellow-700 border-yellow-200" },
  nonveg: { label: "Non-Veg", cls: "bg-red-50 text-red-700 border-red-200" },
};

export default function App() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [booting, setBooting] = useState(true);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [cart, setCart] = useState<CartState | null>(null);
  const [activeOrder, setActiveOrder] = useState<OrderDetail | null>(null);
  const [showProfile, setShowProfile] = useState(false);
  const [cartBusy, setCartBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(false);

  const chatEndRef = useRef<HTMLDivElement>(null);
  const orderStreamAbort = useRef<AbortController | null>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const voiceSupported = getSpeechRecCtor() !== null;
  const ttsSupported = typeof window !== "undefined" && "speechSynthesis" in window;

  const stopSpeaking = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }, []);

  const speakText = useCallback(
    (rawText: string) => {
      if (!speakReplies || !ttsSupported || !rawText.trim()) return;
      stopSpeaking();
      const cleaned = stripMarkdownForSpeech(rawText);
      if (!cleaned) return;
      const utter = new SpeechSynthesisUtterance(cleaned.slice(0, 600));
      utter.lang = "en-IN";
      const voices = window.speechSynthesis.getVoices();
      const inVoice = voices.find((v) => v.lang.toLowerCase().startsWith("en-in"));
      if (inVoice) utter.voice = inVoice;
      window.speechSynthesis.speak(utter);
    },
    [speakReplies, ttsSupported, stopSpeaking]
  );

  const toggleVoiceInput = () => {
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    const Ctor = getSpeechRecCtor();
    if (!Ctor) return;
    stopSpeaking();
    const rec = new Ctor();
    rec.lang = "en-IN"; // picks up Indian English + Hinglish dish terms cleanly
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = (e) => {
      let transcript = "";
      for (let i = 0; i < e.results.length; i++) {
        transcript += e.results[i][0].transcript;
      }
      setInput(transcript.trim());
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  };

  const refreshCart = useCallback(async () => {
    try {
      setCart(await fetchCart());
    } catch {
      // ignore transient errors
    }
  }, []);

  const watchOrder = useCallback((orderId: string) => {
    orderStreamAbort.current?.abort();
    const ac = new AbortController();
    orderStreamAbort.current = ac;

    fetchOrderDetail(orderId)
      .then((d) => setActiveOrder(d))
      .catch(() => undefined);

    streamOrderEvents(
      orderId,
      (evtName, data) => {
        if (typeof data.status === "string") {
          setActiveOrder(data as unknown as OrderDetail);
        } else if (evtName === "status" && typeof data.to_status === "string") {
          const nextStatus = String(data.to_status);
          setActiveOrder((prev) =>
            prev && prev.order_id === orderId
              ? {
                  ...prev,
                  status: nextStatus,
                  timeline: [
                    ...prev.timeline,
                    {
                      from_status: (data.from_status as string) || null,
                      to_status: nextStatus,
                      note: data.note as string | undefined,
                    },
                  ],
                }
              : prev
          );
          const statusMsgId = `live-order-${orderId}`;
          const statusLine = `**Live Update · Order ${orderId}:** **${nextStatus.replace(/_/g, " ")}** — ${
            STATUS_CHAT_COPY[nextStatus] || "Status updated."
          }`;
          setMessages((prev) => {
            const exists = prev.some((m) => m.id === statusMsgId);
            if (exists) {
              return prev.map((m) => (m.id === statusMsgId ? { ...m, content: statusLine } : m));
            }
            return [...prev, { id: statusMsgId, role: "assistant", content: statusLine }];
          });
        }
      },
      ac.signal
    ).catch(() => undefined);
  }, []);

  // Hydrate auth session on load
  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setBooting(false);
      return;
    }
    fetchProfile()
      .then(async (profile) => {
        setUser(profile);
        await refreshCart();
        const oRes = await fetchOrders().catch(() => ({ orders: [] }));
        const latest = oRes.orders[0];
        if (latest) watchOrder(latest.order_id);
      })
      .catch(() => {
        setStoredToken(null);
      })
      .finally(() => setBooting(false));

    return () => {
      orderStreamAbort.current?.abort();
    };
  }, [refreshCart, watchOrder]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleAuth = async (token: string, profile: UserProfile) => {
    setStoredToken(token);
    setUser(profile);
    setMessages([]);
    setSessionId(null);
    await refreshCart();
  };

  const handleLogout = () => {
    orderStreamAbort.current?.abort();
    recognitionRef.current?.stop();
    stopSpeaking();
    setStoredToken(null);
    setUser(null);
    setMessages([]);
    setSessionId(null);
    setCart(null);
    setActiveOrder(null);
  };

  const handleNewChat = () => {
    setSessionId(null);
    setMessages([]);
  };

  const handleSend = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;

    setInput("");
    setSending(true);

    const userMsg: ChatMsg = { id: `u-${Date.now()}`, role: "user", content: text };
    const assistantId = `a-${Date.now()}`;
    const placeholder: ChatMsg = {
      id: assistantId,
      role: "assistant",
      content: "",
      toolCalls: [],
      streaming: true,
    };
    setMessages((prev) => [...prev, userMsg, placeholder]);

    let latestPreview: OrderPreview | undefined;
    let shouldRefreshCart = false;
    let placedOrderId: string | null = null;

    try {
      await streamChat(text, sessionId, (eventName, data) => {
        if (eventName === "session" && typeof data.session_id === "string") {
          setSessionId(data.session_id);
        } else if (eventName === "tool_start") {
          const tc: ToolTrace = {
            name: String(data.name || "tool"),
            args: (data.args as Record<string, unknown>) || {},
            pending: true,
          };
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, toolCalls: [...(m.toolCalls || []), tc] } : m
            )
          );
        } else if (eventName === "tool_end") {
          const name = String(data.name || "");
          const res = (data.result as Record<string, unknown>) || {};
          if (["add_to_cart", "update_cart_item", "view_cart", "place_order"].includes(name)) {
            shouldRefreshCart = true;
          }
          if (name === "preview_order" && res.ok === true && res.confirmation_id) {
            latestPreview = res as unknown as OrderPreview;
          }
          if (name === "place_order" && res.ok === true && typeof res.order_id === "string") {
            placedOrderId = res.order_id;
          }
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== assistantId) return m;
              const calls = [...(m.toolCalls || [])];
              const idx = calls.findIndex((c) => c.pending && c.name === name);
              const updated: ToolTrace = {
                name,
                args: (data.args as Record<string, unknown>) || {},
                ok: data.ok !== false,
                error_code: (data.error_code as string) || null,
                latency_ms: data.latency_ms as number | undefined,
                result: res,
                pending: false,
              };
              if (idx >= 0) calls[idx] = updated;
              else calls.push(updated);
              return { ...m, toolCalls: calls, preview: latestPreview ?? m.preview };
            })
          );
        } else if (eventName === "token") {
          const chunk = String(data.text ?? "");
          const replace = data.replace === true;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, content: replace ? chunk : m.content + chunk }
                : m
            )
          );
        } else if (eventName === "done") {
          const finalContent = String(data.content || "");
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    content: finalContent || m.content,
                    latencyMs: data.latency_ms as number | undefined,
                    costUsd: data.cost_usd as number | undefined,
                    preview: latestPreview ?? m.preview,
                    streaming: false,
                  }
                : m
            )
          );
          if (finalContent) speakText(finalContent);
        }
      });

      if (shouldRefreshCart) await refreshCart();
      if (placedOrderId) watchOrder(placedOrderId);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Something went wrong.";
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? { ...m, content: `⚠️ ${msg}`, streaming: false }
            : m
        )
      );
    } finally {
      setSending(false);
    }
  };

  const handleConfirmPreview = async (preview: OrderPreview, confirmHighValue: boolean) => {
    try {
      const res = await placeOrder(preview.confirmation_id, confirmHighValue);
      setMessages((prev) => [
        ...prev.map((m) =>
          m.preview?.confirmation_id === preview.confirmation_id ? { ...m, preview: undefined } : m
        ),
        {
          id: `sys-${Date.now()}`,
          role: "assistant",
          content: `**Order placed!** Your order **${res.order_id}** from **${preview.restaurant_name}** (₹${res.total_inr}) is confirmed and arriving in ~${res.eta_minutes} mins. Live tracking is active on the right →`,
        },
      ]);
      await refreshCart();
      watchOrder(res.order_id);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Order failed.";
      setMessages((prev) => [
        ...prev,
        { id: `err-${Date.now()}`, role: "assistant", content: `⚠️ Could not place order: ${msg}` },
      ]);
    }
  };

  const handleCartQty = async (dishId: string, qty: number) => {
    setCartBusy(true);
    try {
      setCart(await updateCartQty(dishId, Math.max(0, qty)));
    } finally {
      setCartBusy(false);
    }
  };

  const handleClearCart = async () => {
    setCartBusy(true);
    try {
      setCart(await clearCart());
    } finally {
      setCartBusy(false);
    }
  };

  const handleCheckoutPreview = async () => {
    setCartBusy(true);
    try {
      const prev = await createOrderPreview();
      setMessages((m) => [
        ...m,
        {
          id: `prev-${Date.now()}`,
          role: "assistant",
          content: `Here's your fresh order preview from **${prev.restaurant_name}**. Review the total and confirm below:`,
          preview: prev,
        },
      ]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unable to preview order.";
      setMessages((m) => [...m, { id: `e-${Date.now()}`, role: "assistant", content: `⚠️ ${msg}` }]);
    } finally {
      setCartBusy(false);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    try {
      await cancelOrder(orderId);
      watchOrder(orderId);
    } catch {
      // ignore
    }
  };

  if (booting) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#F7F7F7]">
        <div className="flex items-center gap-2 text-sm font-semibold text-brand-500">
          <Flame className="h-5 w-5 animate-pulse" />
          Loading Twiggy Genie...
        </div>
      </div>
    );
  }

  if (!user) return <AuthScreen onAuth={handleAuth} />;

  const dietMeta = DIET_BADGE[user.diet] || DIET_BADGE.nonveg;

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#F7F7F7]">
      {/* Left Sidebar */}
      <aside className="hidden w-[264px] shrink-0 flex-col justify-between border-r border-gray-200/80 bg-white p-4 lg:flex">
        <div className="space-y-5">
          {/* Logo */}
          <div className="flex items-center gap-2.5 px-1">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-500 text-white shadow-sm">
              <Flame className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-[15px] font-extrabold leading-tight text-ink">Twiggy Genie</h1>
              <p className="text-[11px] font-medium text-ink-light">MCP Food Assistant</p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleNewChat}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-brand-200 bg-brand-50 py-2.5 text-xs font-bold text-brand-600 transition hover:bg-brand-100"
          >
            <MessageSquarePlus className="h-4 w-4" />
            New Order Chat
          </button>

          {/* Active Safety Profile */}
          <div className="rounded-2xl border border-gray-100 bg-[#FAFAFA] p-3.5">
            <div className="mb-2 flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-ink-muted">
                <ShieldCheck className="h-3.5 w-3.5 text-brand-500" />
                Active Guardrails
              </span>
              <button
                type="button"
                onClick={() => setShowProfile(true)}
                className="rounded-md p-1 text-ink-light hover:bg-white hover:text-brand-600"
                title="Edit preferences"
              >
                <Settings2 className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${dietMeta.cls}`}>
                {dietMeta.label}
              </span>
              {user.allergens.map((a) => (
                <span
                  key={a}
                  className="rounded-full border border-red-200 bg-red-50 px-2 py-0.5 text-[11px] font-semibold capitalize text-red-600"
                >
                  No {a.replace("_", " ")}
                </span>
              ))}
            </div>
            <div className="mt-3 space-y-1 text-[11px] text-ink-muted">
              <div className="flex items-center gap-1.5">
                <MapPin className="h-3.5 w-3.5 text-brand-500" />
                <span className="truncate">{user.city}</span>
              </div>
              <div className="flex items-center gap-1.5">
                <Wallet className="h-3.5 w-3.5 text-brand-500" />
                <span>Budget ₹{user.default_budget}</span>
              </div>
            </div>
          </div>

          {/* Quick prompts */}
          <div>
            <p className="mb-2 px-1 text-[11px] font-bold uppercase tracking-wide text-ink-light">
              Quick Ideas
            </p>
            <div className="space-y-1.5">
              {QUICK_PROMPTS.map((q) => (
                <button
                  key={q}
                  type="button"
                  disabled={sending}
                  onClick={() => handleSend(q)}
                  className="w-full rounded-xl border border-gray-100 bg-white px-3 py-2 text-left text-[12px] text-ink-muted transition hover:border-brand-200 hover:bg-brand-50/50 hover:text-ink disabled:opacity-50"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* User footer */}
        <div className="flex items-center justify-between border-t border-gray-100 pt-3">
          <div className="min-w-0">
            <p className="truncate text-xs font-bold text-ink">{user.full_name || "Guest User"}</p>
            <p className="truncate text-[11px] text-ink-light">{user.email}</p>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title="Sign out"
            className="rounded-lg p-2 text-ink-light hover:bg-gray-100 hover:text-red-500"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </aside>

      {/* Center Chat */}
      <main className="flex min-w-0 flex-1 flex-col">
        {/* Top bar (mobile friendly) */}
        <header className="flex items-center justify-between border-b border-gray-200/80 bg-white px-5 py-3">
          <div className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-500 text-white lg:hidden">
              <Flame className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-sm font-bold text-ink">Chat with Genie</h2>
              <p className="text-[11px] text-ink-light">
                {user.city} · {dietMeta.label}
                {user.allergens.length > 0 ? ` · No ${user.allergens.join(", ")}` : ""}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {ttsSupported && (
              <button
                type="button"
                onClick={() => {
                  setSpeakReplies((prev) => {
                    if (prev) stopSpeaking();
                    return !prev;
                  });
                }}
                title={speakReplies ? "Mute voice replies" : "Read replies aloud"}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition ${
                  speakReplies
                    ? "border-brand-300 bg-brand-50 text-brand-600"
                    : "border-gray-200 bg-white text-ink-muted hover:border-brand-200 hover:text-brand-600"
                }`}
              >
                {speakReplies ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
                <span className="hidden sm:inline">{speakReplies ? "Voice On" : "Voice Off"}</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setShowProfile(true)}
              className="rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs font-semibold text-ink-muted hover:border-brand-200 hover:text-brand-600 lg:hidden"
            >
              Profile
            </button>
            <span className="hidden items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 sm:inline-flex">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              MCP Connected
            </span>
          </div>
        </header>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
          <div className="mx-auto max-w-2xl space-y-5">
            {messages.length === 0 ? (
              <div className="mt-12 text-center">
                <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-500 text-white shadow-soft">
                  <Sparkles className="h-7 w-7" />
                </div>
                <h3 className="text-xl font-extrabold text-ink">What are you craving today?</h3>
                <p className="mx-auto mt-1.5 max-w-sm text-sm text-ink-muted">
                  Tell Genie your budget, spice level, or cuisine. Every dish is checked against
                  your diet &amp; allergies in code before entering your cart.
                </p>
                <div className="mt-6 grid gap-2 sm:grid-cols-2">
                  {QUICK_PROMPTS.map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => handleSend(q)}
                      className="rounded-2xl border border-gray-200/80 bg-white px-4 py-3 text-left text-xs font-medium text-ink shadow-soft transition hover:border-brand-300 hover:bg-brand-50/40"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {msg.role === "user" ? (
                    <div className="max-w-[80%] rounded-2xl rounded-br-md bg-brand-500 px-4 py-2.5 text-[14px] font-medium text-white shadow-sm">
                      {msg.content}
                    </div>
                  ) : (
                    <div className="w-full max-w-[92%] rounded-2xl rounded-bl-md border border-gray-100 bg-white px-4 py-3.5 shadow-soft">
                      {msg.toolCalls && msg.toolCalls.length > 0 && (
                        <ToolCallTrace calls={msg.toolCalls} />
                      )}
                      {msg.content ? (
                        <MessageText text={msg.content} />
                      ) : msg.streaming ? (
                        <div className="flex items-center gap-1.5 py-1 text-xs font-medium text-ink-light">
                          <span className="h-2 w-2 animate-bounce rounded-full bg-brand-500" />
                          <span className="h-2 w-2 animate-bounce rounded-full bg-brand-400 [animation-delay:120ms]" />
                          <span className="h-2 w-2 animate-bounce rounded-full bg-brand-300 [animation-delay:240ms]" />
                          <span className="ml-1">Thinking...</span>
                        </div>
                      ) : null}

                      {msg.preview && (
                        <OrderPreviewCard
                          preview={msg.preview}
                          onConfirm={handleConfirmPreview}
                          onDismiss={() =>
                            setMessages((prev) =>
                              prev.map((m) => (m.id === msg.id ? { ...m, preview: undefined } : m))
                            )
                          }
                        />
                      )}

                      {!msg.streaming && msg.latencyMs ? (
                        <p className="mt-2 text-[10px] text-ink-light">
                          {(msg.latencyMs / 1000).toFixed(1)}s
                          {typeof msg.costUsd === "number" && msg.costUsd > 0
                            ? ` · $${msg.costUsd.toFixed(5)}`
                            : ""}
                        </p>
                      ) : null}
                    </div>
                  )}
                </div>
              ))
            )}
            <div ref={chatEndRef} />
          </div>
        </div>

        {/* Input bar */}
        <div className="border-t border-gray-200/80 bg-white px-4 py-3.5 sm:px-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="mx-auto flex max-w-2xl items-center gap-2 rounded-2xl border border-gray-200 bg-[#FAFAFA] p-1.5 pl-4 transition focus-within:border-brand-500 focus-within:bg-white focus-within:ring-2 focus-within:ring-brand-100"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={sending}
              placeholder={
                listening
                  ? "Listening (English / Hinglish)..."
                  : "e.g. Spicy veg dinner under ₹300, or use mic..."
              }
              className="flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-light"
            />
            {voiceSupported && (
              <button
                type="button"
                disabled={sending}
                onClick={toggleVoiceInput}
                title={listening ? "Stop listening" : "Voice order (en-IN / Hinglish)"}
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition ${
                  listening
                    ? "animate-pulse bg-red-500 text-white"
                    : "bg-white text-ink-muted ring-1 ring-gray-200 hover:text-brand-600 hover:ring-brand-200"
                } disabled:opacity-40`}
              >
                {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
            )}
            <button
              type="submit"
              disabled={sending || !input.trim()}
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-500 text-white transition hover:bg-brand-600 disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
      </main>

      {/* Right Cart & Live Order Tracker */}
      <div className="hidden w-[312px] shrink-0 md:block">
        <CartAndOrdersPanel
          cart={cart}
          budget={user.default_budget}
          activeOrder={activeOrder}
          onUpdateQty={handleCartQty}
          onClearCart={handleClearCart}
          onCheckoutPreview={handleCheckoutPreview}
          onCancelOrder={handleCancelOrder}
          busy={cartBusy}
        />
      </div>

      {showProfile && (
        <ProfileModal
          user={user}
          onClose={() => setShowProfile(false)}
          onSaved={(updated) => {
            setUser(updated);
            refreshCart();
          }}
        />
      )}
    </div>
  );
}
