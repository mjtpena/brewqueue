import { useEffect, useState } from "react";

export interface MenuItem {
  id: number;
  name: string;
  category: string;
  price_cents: number;
  price_formatted: string;
  is_available: boolean;
  description: string;
  updated_at: string;
}

export interface CafeMenuResponse {
  cafe: {
    slug: string;
    name: string;
    notice: string;
  };
  items: MenuItem[];
}

const POLL_MS = 1500;

function latestUpdatedAt(items: MenuItem[], fallback: string): string {
  return items.reduce(
    (max, it) => (it.updated_at > max ? it.updated_at : max),
    fallback
  );
}

function mergeItems(current: MenuItem[], changed: MenuItem[]): MenuItem[] {
  if (changed.length === 0) return current;
  const byId = new Map(changed.map((it) => [it.id, it]));
  return current.map((it) => byId.get(it.id) ?? it);
}

export function useCafeMenu(slug = "two-shots") {
  const [menu, setMenu] = useState<CafeMenuResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    // Delta sync: after one full load, each poll asks only for items whose
    // updated_at is newer than the latest one this client has seen.
    let since = "";
    const load = async () => {
      const base = `/api/cafes/${encodeURIComponent(slug)}/menu`;
      const url = since ? `${base}?since=${encodeURIComponent(since)}` : base;
      try {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`Menu load failed (${res.status})`);
        const data = (await res.json()) as CafeMenuResponse;
        if (!active) return;
        const isDelta = since !== "";
        since = latestUpdatedAt(data.items, since);
        setMenu((prev) =>
          isDelta && prev
            ? { ...data, items: mergeItems(prev.items, data.items) }
            : data
        );
        setError(null);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load menu");
        }
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [slug]);

  const toggleSoldOut = async (item: MenuItem) => {
    const res = await fetch(`/api/menu-items/${item.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_available: !item.is_available }),
    }).catch(() => null);
    if (!res || !res.ok) {
      setError(`Failed to update ${item.name} (${res?.status ?? "network error"})`);
      return;
    }
    setError(null);
    const updated = (await res.json()) as MenuItem;
    setMenu((prev) =>
      prev
        ? {
            ...prev,
            items: prev.items.map((it) => (it.id === updated.id ? updated : it)),
          }
        : prev
    );
  };

  return { menu, error, toggleSoldOut };
}
