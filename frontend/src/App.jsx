import { useState } from "react";

import AuthPage from "./auth/AuthPage.jsx";
import { logout } from "./auth/api.js";
import HomePage from "./home/HomePage.jsx";

export default function App() {
  const [session, setSession] = useState(null);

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
