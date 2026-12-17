/**
 * React authentication context managing JWT login, logout, and session persistence across page refreshes.
 */

import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import {
  apiRequest,
  clearAuthSession,
  getStoredToken,
  getStoredUser,
  registerUnauthorizedHandler,
  saveAuthSession,
} from '../api/client';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => getStoredUser());
  const [isAuthenticated, setIsAuthenticated] = useState(() => Boolean(getStoredToken()));
  const [checkingSession, setCheckingSession] = useState(() => Boolean(getStoredToken()));
  const [sessionNotice, setSessionNotice] = useState('');

  const handleUnauthorized = useCallback((message) => {
    clearAuthSession();
    setUser(null);
    setIsAuthenticated(false);
    setSessionNotice(message || 'Session expired. Please sign in again.');
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(handleUnauthorized);
  }, [handleUnauthorized]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setCheckingSession(false);
      return;
    }

    let cancelled = false;
    apiRequest('/api/auth/me')
      .then((profile) => {
        if (cancelled) return;
        setUser(profile);
        setIsAuthenticated(true);
      })
      .catch(() => {
        if (cancelled) return;
        clearAuthSession();
        setUser(null);
        setIsAuthenticated(false);
      })
      .finally(() => {
        if (!cancelled) setCheckingSession(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const login = async (email, password, rememberMe) => {
    setSessionNotice('');
    const result = await apiRequest('/api/auth/login', {
      method: 'POST',
      auth: false,
      body: { email, password, remember_me: rememberMe },
    });
    saveAuthSession(result.access_token, result.user, rememberMe);
    setUser(result.user);
    setIsAuthenticated(true);
    return result.user;
  };

  const logout = async () => {
    try {
      if (getStoredToken()) {
        await apiRequest('/api/auth/logout', { method: 'POST' });
      }
    } catch {
      // Clear local session even if token has already expired
    } finally {
      clearAuthSession();
      setUser(null);
      setIsAuthenticated(false);
      setSessionNotice('');
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated,
        checkingSession,
        sessionNotice,
        clearSessionNotice: () => setSessionNotice(''),
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider.');
  }
  return ctx;
}
