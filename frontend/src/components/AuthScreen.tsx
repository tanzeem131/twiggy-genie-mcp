import React, { useState } from "react";
import { Flame, ShieldCheck, Sparkles } from "lucide-react";
import { loginUser, signupUser } from "../api";
import { ALLERGENS, CITIES, type DietType, type UserProfile } from "../types";

interface Props {
  onAuth: (token: string, user: UserProfile) => void;
}

const DIET_OPTIONS: Array<{ value: DietType; label: string }> = [
  { value: "veg", label: "Veg" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Egg" },
  { value: "nonveg", label: "Non-Veg" },
];

export const AuthScreen: React.FC<Props> = ({ onAuth }) => {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState<string>("Bengaluru");
  const [budget, setBudget] = useState<string>("500");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "login") {
        const res = await loginUser(email.trim(), password);
        onAuth(res.access_token, res.user);
      } else {
        const res = await signupUser({
          email: email.trim(),
          password,
          full_name: fullName.trim() || undefined,
          diet,
          allergens,
          city,
          default_budget: Math.max(50, Number(budget) || 500),
        });
        onAuth(res.access_token, res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F7F7F7] px-4 py-8">
      <div className="grid w-full max-w-[880px] overflow-hidden rounded-3xl bg-white shadow-card md:grid-cols-5">
        {/* Left brand panel */}
        <div className="relative flex flex-col justify-between bg-gradient-to-br from-[#FC8019] to-[#E56F0D] p-8 text-white md:col-span-2">
          <div>
            <div className="inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-white/20 backdrop-blur">
              <Flame className="h-6 w-6 text-white" />
            </div>
            <h1 className="mt-5 text-3xl font-extrabold tracking-tight">Twiggy Genie</h1>
            <p className="mt-2 text-sm leading-relaxed text-orange-50">
              Your AI food-ordering assistant powered by MCP — safe, fast, and tailored to your
              diet &amp; allergies.
            </p>
          </div>

          <div className="mt-8 space-y-3 text-xs text-orange-50">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <span>Code-level allergen &amp; diet protection</span>
            </div>
            <div className="flex items-center gap-2.5">
              <Sparkles className="h-4 w-4 shrink-0" />
              <span>Live MCP tool trace &amp; order tracking</span>
            </div>
          </div>
        </div>

        {/* Right form panel */}
        <div className="p-7 md:col-span-3 md:p-9">
          <div className="mb-6 flex gap-1 rounded-xl bg-gray-100 p-1">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`flex-1 rounded-lg py-2 text-sm font-semibold transition ${
                mode === "login" ? "bg-white text-ink shadow-sm" : "text-ink-muted hover:text-ink"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("signup");
                setError(null);
              }}
              className={`flex-1 rounded-lg py-2 text-sm font-semibold transition ${
                mode === "signup" ? "bg-white text-ink shadow-sm" : "text-ink-muted hover:text-ink"
              }`}
            >
              Create Account
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "signup" && (
              <div>
                <label className="mb-1 block text-xs font-semibold text-ink-muted">Full Name (optional)</label>
                <input
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Aarav Sharma"
                  className="w-full rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
                />
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-semibold text-ink-muted">Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-ink-muted">Password</label>
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
              />
            </div>

            {mode === "signup" && (
              <div className="space-y-3 rounded-2xl border border-orange-100 bg-brand-50/50 p-3.5">
                <div>
                  <span className="mb-1.5 block text-[11px] font-bold uppercase tracking-wide text-ink-muted">
                    Diet Preference
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {DIET_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => setDiet(opt.value)}
                        className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
                          diet === opt.value
                            ? "bg-brand-500 text-white"
                            : "bg-white text-ink-muted ring-1 ring-gray-200 hover:ring-brand-200"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <span className="mb-1.5 block text-[11px] font-bold uppercase tracking-wide text-ink-muted">
                    Allergens (Zero Tolerance)
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {ALLERGENS.map((a) => {
                      const active = allergens.includes(a);
                      return (
                        <button
                          key={a}
                          type="button"
                          onClick={() => toggleAllergen(a)}
                          className={`rounded-full px-2.5 py-1 text-[11px] font-semibold capitalize transition ${
                            active
                              ? "bg-red-500 text-white"
                              : "bg-white text-ink-muted ring-1 ring-gray-200 hover:ring-red-200"
                          }`}
                        >
                          {a.replace("_", " ")}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-ink-muted">
                      City
                    </label>
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="w-full rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-xs outline-none focus:border-brand-500"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-ink-muted">
                      Default Budget (₹)
                    </label>
                    <input
                      type="number"
                      min={50}
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                      className="w-full rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-xs outline-none focus:border-brand-500"
                    />
                  </div>
                </div>
              </div>
            )}

            {error && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-xl bg-brand-500 py-3 text-sm font-bold text-white shadow-sm transition hover:bg-brand-600 disabled:opacity-60"
            >
              {loading ? "Please wait..." : mode === "login" ? "Sign In to Genie" : "Create Account & Start"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
