import { useEffect, useRef, useState } from "react";

import { setSessionRenewer } from "./api/client.js";
import AuthPage from "./auth/AuthPage.jsx";
import { logout, refresh } from "./auth/api.js";
import HomePage from "./home/HomePage.jsx";

export default function App() {
  const [session, setSession] = useState(null);
  const sessionRef = useRef(session);
  sessionRef.current = session;

  // Access tokens expire after an hour. When a request is rejected, trade the refresh token for a
  // new session and retry; if that fails too, go back to the login page.
  useEffect(() => {
    let pending = null;
    setSessionRenewer(() => {
      const current = sessionRef.current;
      if (!current) return Promise.resolve(null);
      // Several requests can fail at once; they share one refresh, since a refresh token works once.
      pending ??= refresh(current.refresh_token)
        .then((result) => {
          const renewed = { ...result, email: current.email };
          sessionRef.current = renewed;
          setSession(renewed);
          return renewed.access_token;
        })
        .catch(() => {
          setSession(null);
          return null;
        })
        .finally(() => {
          pending = null;
        });
      return pending;
    });
    return () => setSessionRenewer(null);
  }, []);

  async function handleLogout() {
    const token = session.access_token;
    // Leave the app immediately; revoking the token server-side is best effort.
    setSession(null);
    try {
      await logout(token);
    } catch {
      // The local session is already gone, so there is nothing to recover.
    }
  }

  if (!session) {
    return <AuthPage onAuthenticated={setSession} />;
  }
  return (
    <HomePage
      email={session.email}
      accessToken={session.access_token}
      onLogout={handleLogout}
    />
  );
}
