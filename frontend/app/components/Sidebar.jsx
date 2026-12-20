"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { getCurrentUser } from "@/lib/api";
import "./sidebar.css";

export default function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  const [open, setOpen] = useState(false);
  const menu = useRef(null);

  useEffect(() => {
    const token = window.localStorage.getItem("supply_agent_token");
    if (!token) { setReady(true); router.replace("/login"); return; }
    getCurrentUser().then((currentUser) => {
      setUser(currentUser);
      window.localStorage.setItem("supply_agent_user", JSON.stringify(currentUser));
      setReady(true);
    }).catch(() => {
      window.localStorage.removeItem("supply_agent_token");
      window.localStorage.removeItem("supply_agent_user");
      setReady(true);
      router.replace("/login");
    });
  }, [router]);

  useEffect(() => {
    const close = (event) => { if (menu.current && !menu.current.contains(event.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  function logout() {
    window.localStorage.removeItem("supply_agent_token");
    window.localStorage.removeItem("supply_agent_user");
    router.replace("/login");
  }

  if (!ready || typeof window === "undefined" || !window.localStorage.getItem("supply_agent_token")) return null;

  return <header className="app-topbar">
    <Link className="app-topbar-brand" href="/"><span className="brand-mark">SC</span><span>Supply agent</span></Link>
    <nav className="app-topbar-nav" aria-label="Main navigation">
      <Link className={pathname === "/" ? "active" : ""} href="/">Agent</Link>
      <Link className={pathname === "/setup" ? "active" : ""} href="/setup">Setup</Link>
    </nav>
    <div className="account-menu" ref={menu}>
      <button className="account-trigger" type="button" onClick={() => setOpen((current) => !current)} aria-expanded={open}>
        <span className="account-avatar">{(user?.name || user?.email || "U").slice(0, 1).toUpperCase()}</span>
      </button>
      {open && <div className="account-dropdown"><span className="account-name">{user?.name || "Account"}</span><span className="account-dropdown-email">{user?.email}</span><button type="button" onClick={logout}>Log out</button></div>}
    </div>
  </header>;
}
