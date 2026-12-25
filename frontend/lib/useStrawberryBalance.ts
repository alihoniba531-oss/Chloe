"use client";

import { useEffect, useState } from "react";
import { getUsername, updateBalance, apiFetch } from "@/lib/auth";
import { API_BASE as API } from "@/lib/config";
import { createPollGovernor, EMBED_VISIBILITY_EVENT } from "@/lib/ergo";

export function useStrawberryBalance(): number | null {
  const [balance, setBalance] = useState<number | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    let cancelled = false;
    let latestRequest = 0;
    const governor = createPollGovernor(60000);
    let iframeVisible = true;
    const currentEnv = () => ({
      docHidden: typeof document !== "undefined" && document.visibilityState === "hidden",
      iframeVisible,
      nowMs: Date.now(),
    });
    let lastEnv = currentEnv();

    const fetchBalance = () => {
      const username = getUsername();
      const requestId = ++latestRequest;
      if (!username) {
        setBalance(null);
        return;
      }
      apiFetch(`${API}/strawberry`)
        .then(r => r.json())
        .then(data => {
          if (cancelled || requestId !== latestRequest) return;
          if (typeof data?.balance === "number") {
            setBalance(data.balance);
            updateBalance(data.balance);
          }
        })
        .catch(() => {});
    };

    const tick = () => {
      const env = currentEnv();
      lastEnv = env;
      if (governor.shouldTick(env)) fetchBalance();
    };
    const onVisibility = () => {
      const next = currentEnv();
      const transition = governor.onVisibilityChange(lastEnv, next);
      lastEnv = next;
      if (transition.shouldCatchUp && governor.shouldTick(next)) fetchBalance();
    };
    const onMessage = (event: MessageEvent) => {
      if (typeof window === "undefined" || typeof window.location === "undefined") return;
      if (event.origin !== window.location.origin) return;
      if (event.data?.type !== EMBED_VISIBILITY_EVENT) return;
      if (typeof event.data?.visible !== "boolean") return;
      if (event.data.visible === iframeVisible) return;
      iframeVisible = event.data.visible;
      const next = currentEnv();
      const transition = governor.onVisibilityChange(lastEnv, next);
      lastEnv = next;
      if (transition.shouldCatchUp && governor.shouldTick(next)) fetchBalance();
    };

    if (governor.shouldTick(currentEnv())) fetchBalance();
    const timer = setInterval(tick, 60000);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibility);
    }
    window.addEventListener("message", onMessage);
    window.addEventListener("storage", fetchBalance);
    window.addEventListener("chloe-user-changed", fetchBalance);
    return () => {
      cancelled = true;
      clearInterval(timer);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibility);
      }
      window.removeEventListener("message", onMessage);
      window.removeEventListener("storage", fetchBalance);
      window.removeEventListener("chloe-user-changed", fetchBalance);
    };
  }, []);

  return balance;
}
