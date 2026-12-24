import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError, getStoredToken, registerUnauthorizedHandler, setStoredToken } from "../api/client";
import type { User } from "../types/api";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  sessionNotice: string | null;
  clearNotice: () => void;
  login: (email: string, password: string) => Promise<void>;
  signup: (email: string, username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  const handleUnauthorized = useCallback(() => {
    setUser(null);
    setStoredToken(null);
    setSessionNotice("Your session expired or was logged out. Please sign in again.");
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(handleUnauthorized);
  }, [handleUnauthorized]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return;
    }
    api
      .me()
      .then((u) => setUser(u))
      .catch((err) => {
        setStoredToken(null);
        setUser(null);
        if (err instanceof ApiError && err.status === 401) {
          setSessionNotice("Your session expired. Please log in again.");
        }
      })
      .finally(() => setLoading(false));
  }, []);

  const login = async (email: string, password: string) => {
    setSessionNotice(null);
    const res = await api.login(email, password);
    setStoredToken(res.access_token);
    setUser(res.user);
  };

  const signup = async (email: string, username: string, password: string) => {
    setSessionNotice(null);
    const res = await api.signup(email, username, password);
    setStoredToken(res.access_token);
    setUser(res.user);
  };

  const logout = async () => {
    try {
      await api.logout();
    } catch {
      // Ignore network errors when clearing local session state.
    } finally {
      setStoredToken(null);
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        sessionNotice,
        clearNotice: () => setSessionNotice(null),
        login,
        signup,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
