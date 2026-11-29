import { useEffect, useState } from "react";
import { Backdrop } from "./components/Backdrop";
import { Sidebar } from "./components/Sidebar";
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

const SIDEBAR_KEY = "forgespec_sidebar";

export function App() {
  const [sessionId, setSessionId] = useState(parseRoute);
  const [collapsed, setCollapsed] = useState(() => {
    const saved = localStorage.getItem(SIDEBAR_KEY);
    return saved ? saved === "collapsed" : window.innerWidth < 1280;
  });
  // Below tablet-landscape width the sidebar folds to a rail so the workbench keeps its columns.
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 1100px)");
    const onChange = () => mq.matches && setCollapsed(true);
    onChange();
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  useEffect(() => {
    const onHash = () => setSessionId(parseRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const toggle = () =>
    setCollapsed((c) => {
      localStorage.setItem(SIDEBAR_KEY, c ? "open" : "collapsed");
      return !c;
    });
  return (
    <div className={`shell ${collapsed ? "sb-collapsed" : ""}`}>
      <Backdrop />
      <Sidebar current={sessionId} collapsed={collapsed} onToggle={toggle} />
      <main className="stage">{sessionId ? <Workbench key={sessionId} sessionId={sessionId} /> : <StartScreen />}</main>
      <Toasts />
    </div>
  );
}
