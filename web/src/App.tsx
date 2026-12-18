import { useEffect, useState } from "react";
import { Backdrop } from "./components/Backdrop";
import { usePrefs } from "./prefs";
import { HistoryDrawer } from "./components/HistoryDrawer";
import { StartScreen } from "./components/StartScreen";
import { Toasts } from "./components/ui";
import { Workbench } from "./components/Workbench";

// Hash routes: "#/" is the start screen, "#/s/<id>" a workbench session.
function parseRoute() {
  const m = location.hash.match(/^#\/s\/([^/?#]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export function navigate(sessionId: string | null) {
  location.hash = sessionId ? `#/s/${encodeURIComponent(sessionId)}` : "#/";
}

export function App() {
  const { theme } = usePrefs();
  const [sessionId, setSessionId] = useState(parseRoute);
  const [historyOpen, setHistoryOpen] = useState(false);
  useEffect(() => {
    const onHash = () => {
      setSessionId(parseRoute());
      setHistoryOpen(false);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return (
    <div className={`shell ${sessionId ? "is-session" : "is-start"}`}>
      {!theme.startsWith("industrial") && <Backdrop />}
      <HistoryDrawer open={historyOpen} current={sessionId} onClose={() => setHistoryOpen(false)} />
      <main className="stage">
        {sessionId ? (
          <Workbench key={sessionId} sessionId={sessionId} onOpenHistory={() => setHistoryOpen(true)} />
        ) : (
          <StartScreen onOpenHistory={() => setHistoryOpen(true)} />
        )}
      </main>
      <Toasts />
    </div>
  );
}
