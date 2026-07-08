import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import {
  signIn,
  signOut,
  confirmSignIn,
  fetchAuthSession,
  getCurrentUser,
} from "aws-amplify/auth";
import "./config";

export interface Session {
  username: string;
  groups: string[];
  idToken: string;
}

interface AuthState {
  session: Session | null;
  loading: boolean;
  needsNewPassword: boolean;
  login: (u: string, p: string) => Promise<void>;
  setNewPassword: (p: string) => Promise<void>;
  logout: () => Promise<void>;
}

const Ctx = createContext<AuthState>(null as any);
export const useAuth = () => useContext(Ctx);

async function readSession(): Promise<Session | null> {
  try {
    const { tokens } = await fetchAuthSession();
    if (!tokens?.idToken) return null;
    const payload: any = tokens.idToken.payload;
    const groups = payload["cognito:groups"] ?? [];
    const { username } = await getCurrentUser();
    return { username, groups, idToken: tokens.idToken.toString() };
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [needsNewPassword, setNeedsNewPassword] = useState(false);

  useEffect(() => {
    readSession().then((s) => {
      setSession(s);
      setLoading(false);
    });
  }, []);

  const refresh = async () => setSession(await readSession());

  const login = async (username: string, password: string) => {
    // start clean so a stale session doesn't trip "already signed in"
    try { await signOut(); } catch {}
    const res = await signIn({ username, password });
    if (res.nextStep?.signInStep === "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED") {
      setNeedsNewPassword(true);
      return;
    }
    await refresh();
  };

  const setNewPassword = async (password: string) => {
    await confirmSignIn({ challengeResponse: password });
    setNeedsNewPassword(false);
    await refresh();
  };

  const logout = async () => {
    await signOut();
    setSession(null);
  };

  return (
    <Ctx.Provider value={{ session, loading, needsNewPassword, login, setNewPassword, logout }}>
      {children}
    </Ctx.Provider>
  );
}
