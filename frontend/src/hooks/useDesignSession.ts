import { useState, useEffect, useCallback, useRef } from "react";
import api from "../services/api";
import type { Session } from "../types";

/** Interval for checking session expiry (every 60 seconds) */
const EXPIRY_CHECK_INTERVAL_MS = 60_000;
/** Warn user when session has less than 30 minutes remaining */
const EXPIRY_WARNING_THRESHOLD_MS = 30 * 60 * 1000;
/** Max items per session */
const MAX_SESSION_ITEMS = 50;
/** Max branches per parent item */
const MAX_BRANCHES_PER_PARENT = 10;

export interface SessionExpiryInfo {
  isExpired: boolean;
  isExpiringSoon: boolean;
  remainingMs: number;
}

export interface UseDesignSessionReturn {
  session: Session | null;
  loading: boolean;
  error: string | null;
  expiryInfo: SessionExpiryInfo;
  /** Select/approve a design item */
  selectItem: (itemId: string) => Promise<void>;
  /** Delete an item from the session */
  deleteItem: (itemId: string) => Promise<void>;
  /** Create a branch from an existing item */
  branchItem: (itemId: string) => Promise<void>;
  /** Refresh the session data from server */
  refresh: () => Promise<void>;
  /** Whether the session has hit the 50-item limit */
  isAtItemLimit: boolean;
  /** Get branch count for a parent item */
  getBranchCount: (parentId: string) => number;
  /** Whether a parent item has reached the 10-branch limit */
  isAtBranchLimit: (parentId: string) => boolean;
}

export function useDesignSession(): UseDesignSessionReturn {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [expiryInfo, setExpiryInfo] = useState<SessionExpiryInfo>({
    isExpired: false,
    isExpiringSoon: false,
    remainingMs: 0,
  });
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const computeExpiryInfo = useCallback((sess: Session | null): SessionExpiryInfo => {
    if (!sess) {
      return { isExpired: false, isExpiringSoon: false, remainingMs: 0 };
    }
    const nowMs = Date.now();
    // ttl is a Unix timestamp in seconds
    const expiresAtMs = sess.ttl * 1000;
    const remainingMs = expiresAtMs - nowMs;

    if (remainingMs <= 0) {
      return { isExpired: true, isExpiringSoon: false, remainingMs: 0 };
    }
    return {
      isExpired: false,
      isExpiringSoon: remainingMs <= EXPIRY_WARNING_THRESHOLD_MS,
      remainingMs,
    };
  }, []);

  const fetchSession = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.get<Session>("/session");
      setSession(response.data);
      setExpiryInfo(computeExpiryInfo(response.data));
    } catch (err: unknown) {
      if (err && typeof err === "object" && "response" in err) {
        const axiosErr = err as { response?: { status?: number; data?: { error?: { message?: string } } } };
        if (axiosErr.response?.status === 410) {
          setError("Your session has expired. Please start a new session.");
          setSession(null);
          setExpiryInfo({ isExpired: true, isExpiringSoon: false, remainingMs: 0 });
        } else {
          setError(axiosErr.response?.data?.error?.message || "Failed to load session.");
        }
      } else {
        setError("Failed to load session.");
      }
    } finally {
      setLoading(false);
    }
  }, [computeExpiryInfo]);

  const selectItem = useCallback(async (itemId: string) => {
    setError(null);
    try {
      await api.post(`/session/select/${itemId}`);
      // Refresh session to get updated state
      await fetchSession();
    } catch (err: unknown) {
      if (err && typeof err === "object" && "response" in err) {
        const axiosErr = err as { response?: { data?: { error?: { message?: string } } } };
        setError(axiosErr.response?.data?.error?.message || "Failed to select item.");
      } else {
        setError("Failed to select item.");
      }
    }
  }, [fetchSession]);

  const deleteItem = useCallback(async (itemId: string) => {
    setError(null);
    try {
      await api.delete(`/session/item/${itemId}`);
      await fetchSession();
    } catch (err: unknown) {
      if (err && typeof err === "object" && "response" in err) {
        const axiosErr = err as { response?: { data?: { error?: { message?: string } } } };
        setError(axiosErr.response?.data?.error?.message || "Failed to delete item.");
      } else {
        setError("Failed to delete item.");
      }
    }
  }, [fetchSession]);

  const branchItem = useCallback(async (itemId: string) => {
    setError(null);
    try {
      await api.post(`/session/branch/${itemId}`);
      // Refresh session to get updated state
      await fetchSession();
    } catch (err: unknown) {
      if (err && typeof err === "object" && "response" in err) {
        const axiosErr = err as { response?: { status?: number; data?: { error?: { message?: string } } } };
        if (axiosErr.response?.status === 409) {
          setError(
            axiosErr.response?.data?.error?.message ||
            "Branch limit reached. Maximum 10 branches per design."
          );
        } else {
          setError(axiosErr.response?.data?.error?.message || "Failed to create branch.");
        }
      } else {
        setError("Failed to create branch.");
      }
    }
  }, [fetchSession]);

  const getBranchCount = useCallback(
    (parentId: string): number => {
      if (!session?.branches) return 0;
      return session.branches[parentId]?.length ?? 0;
    },
    [session]
  );

  const isAtBranchLimit = useCallback(
    (parentId: string): boolean => {
      return getBranchCount(parentId) >= MAX_BRANCHES_PER_PARENT;
    },
    [getBranchCount]
  );

  const isAtItemLimit = session ? session.items.length >= MAX_SESSION_ITEMS : false;

  // Fetch session on mount
  useEffect(() => {
    fetchSession();
  }, [fetchSession]);

  // Periodically check session expiry
  useEffect(() => {
    intervalRef.current = setInterval(() => {
      setExpiryInfo(computeExpiryInfo(session));
    }, EXPIRY_CHECK_INTERVAL_MS);

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current);
      }
    };
  }, [session, computeExpiryInfo]);

  return {
    session,
    loading,
    error,
    expiryInfo,
    selectItem,
    deleteItem,
    branchItem,
    refresh: fetchSession,
    isAtItemLimit,
    getBranchCount,
    isAtBranchLimit,
  };
}
