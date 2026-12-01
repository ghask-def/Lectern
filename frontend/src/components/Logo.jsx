import "./Logo.css";

export const APP_NAME = "Lectern";

export function LogoMark({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="var(--accent)" />
      <path
        d="M7.5 11.2c2.9-1.3 5.7-1.1 8.5.8 2.8-1.9 5.6-2.1 8.5-.8v10.4c-2.9-1.3-5.7-1.1-8.5.8-2.8-1.9-5.6-2.1-8.5-.8z"
        fill="none"
        stroke="var(--on-accent)"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      <path d="M16 12v10.4" stroke="var(--on-accent)" strokeWidth="1.8" />
    </svg>
  );
}

export default function Logo({ size = 28 }) {
  return (
    <span className="logo">
      <LogoMark size={size} />
      <span className="logo-name">{APP_NAME}</span>
    </span>
  );
}
