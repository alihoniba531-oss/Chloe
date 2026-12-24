"use client";

import { useEffect, useState } from "react";
import { getUsername, updateBalance, apiFetch } from "@/lib/auth";
import { API_BASE as API } from "@/lib/config";

export function useStrawberryBalance(): number | null {
  const [balance, setBalance] = useState<number | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    let cancelled = false;
    let latestRequest = 0;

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

    fetchBalance();
    const timer = setInterval(fetchBalance, 60000);
    window.addEventListener("storage", fetchBalance);
    window.addEventListener("chloe-user-changed", fetchBalance);
    return () => {
      cancelled = true;
      clearInterval(timer);
      window.removeEventListener("storage", fetchBalance);
      window.removeEventListener("chloe-user-changed", fetchBalance);
    };
  }, []);

  return balance;
}
