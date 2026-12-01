import { useEffect, useRef, useState } from "react";

import { ChevronDownIcon, LogOutIcon } from "../components/icons.jsx";

export default function UserMenu({ email, onLogout }) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    function handlePointerDown(event) {
      if (!menuRef.current.contains(event.target)) setOpen(false);
    }
    function handleKeyDown(event) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  return (
    <div className="user-menu" ref={menuRef}>
      <button
        type="button"
        className="user-button"
        onClick={() => setOpen((isOpen) => !isOpen)}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <span className="avatar">{email.charAt(0)}</span>
        <span className="user-email">{email}</span>
        <ChevronDownIcon size={16} />
      </button>

      {open && (
        <div className="menu" role="menu">
          <div className="menu-header">
            <div className="menu-label">Signed in as</div>
            <div className="menu-email">{email}</div>
          </div>
          <div className="menu-divider" />
          <button type="button" className="menu-item" role="menuitem" onClick={onLogout}>
            <LogOutIcon size={16} />
            Log out
          </button>
        </div>
      )}
    </div>
  );
}
