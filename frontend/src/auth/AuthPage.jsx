import { useState } from "react";

import Logo from "../components/Logo.jsx";
import { AlertIcon, EyeIcon, EyeOffIcon, MailIcon, Spinner } from "../components/icons.jsx";
import { login, signup } from "./api.js";
import { describeAuthError, SIGNUPS_OPEN } from "./errors.js";
import { MIN_PASSWORD_LENGTH, validateCredentials } from "./validation.js";
import "./AuthPage.css";

const COPY = {
  login: {
    title: "Welcome back",
    subtitle: "Log in to keep learning.",
    submit: "Log in",
  },
  signup: {
    title: "Create your account",
    subtitle: "Turn any topic into a lecture.",
    submit: "Create account",
  },
};

const EMPTY_VALUES = { email: "", password: "", confirm: "" };

export default function AuthPage({ onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [values, setValues] = useState(EMPTY_VALUES);
  const [fieldErrors, setFieldErrors] = useState({});
  const [formError, setFormError] = useState(null);
  const [attempted, setAttempted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [confirmationEmail, setConfirmationEmail] = useState(null);

  const copy = COPY[mode];

  function switchMode(nextMode) {
    setMode(nextMode);
    setValues((current) => ({ ...current, confirm: "" }));
    setFieldErrors({});
    setFormError(null);
    setAttempted(false);
    setConfirmationEmail(null);
  }

  function updateField(field, value) {
    const nextValues = { ...values, [field]: value };
    setValues(nextValues);
    // After the first submit, keep field messages in sync as the user fixes them.
    if (attempted) setFieldErrors(validateCredentials(nextValues, mode));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setAttempted(true);
    setFormError(null);

    const errors = validateCredentials(values, mode);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    const email = values.email.trim();
    setSubmitting(true);
    try {
      const result = await (mode === "login" ? login : signup)(email, values.password);
      if (result.confirmation_required) {
        setConfirmationEmail(email);
      } else {
        onAuthenticated({ ...result, email });
      }
    } catch (error) {
      const { field, message, action } = describeAuthError(error);
      if (field) {
        setFieldErrors({ [field]: message });
      } else {
        setFormError({ message, action });
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-brand">
        <Logo size={32} />
      </div>

      <main className="auth-card">
        {confirmationEmail ? (
          <div className="confirmation">
            <div className="confirmation-icon">
              <MailIcon size={26} />
            </div>
            <h1 className="auth-title">Check your inbox</h1>
            <p className="auth-subtitle">
              We sent a confirmation link to <strong>{confirmationEmail}</strong>. Open it, then
              come back here to log in.
            </p>
            <button type="button" className="btn-primary" onClick={() => switchMode("login")}>
              Back to log in
            </button>
          </div>
        ) : (
          <>
            <header className="auth-header">
              <h1 className="auth-title">{copy.title}</h1>
              <p className="auth-subtitle">{copy.subtitle}</p>
            </header>

            {SIGNUPS_OPEN && (
              <div className="segmented" role="tablist" data-mode={mode}>
                <span className="segmented-indicator" aria-hidden="true" />
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === "login"}
                  onClick={() => mode !== "login" && switchMode("login")}
                >
                  Log in
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === "signup"}
                  onClick={() => mode !== "signup" && switchMode("signup")}
                >
                  Sign up
                </button>
              </div>
            )}

            <form className="auth-form" onSubmit={handleSubmit} noValidate>
              {formError && (
                <div className="alert" role="alert">
                  <AlertIcon size={18} />
                  <p>
                    {formError.message}
                    {formError.action && (
                      <>
                        {" "}
                        <button
                          type="button"
                          className="alert-action"
                          onClick={() => switchMode(formError.action.mode)}
                        >
                          {formError.action.label}
                        </button>
                      </>
                    )}
                  </p>
                </div>
              )}

              <Field id="email" label="Email" error={fieldErrors.email}>
                <input
                  id="email"
                  className="input"
                  type="email"
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={values.email}
                  onChange={(event) => updateField("email", event.target.value)}
                  aria-invalid={Boolean(fieldErrors.email)}
                  aria-describedby={fieldErrors.email ? "email-message" : undefined}
                  autoFocus
                />
              </Field>

              <Field
                id="password"
                label="Password"
                error={fieldErrors.password}
                hint={mode === "signup" ? `At least ${MIN_PASSWORD_LENGTH} characters.` : null}
              >
                <div className="input-wrap">
                  <input
                    id="password"
                    className="input"
                    type={showPassword ? "text" : "password"}
                    autoComplete={mode === "login" ? "current-password" : "new-password"}
                    placeholder={mode === "login" ? "Your password" : "Create a password"}
                    value={values.password}
                    onChange={(event) => updateField("password", event.target.value)}
                    aria-invalid={Boolean(fieldErrors.password)}
                    aria-describedby="password-message"
                  />
                  <button
                    type="button"
                    className="input-action"
                    onClick={() => setShowPassword((shown) => !shown)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOffIcon size={18} /> : <EyeIcon size={18} />}
                  </button>
                </div>
              </Field>

              {mode === "signup" && (
                <Field id="confirm" label="Confirm password" error={fieldErrors.confirm}>
                  <input
                    id="confirm"
                    className="input"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    placeholder="Re-enter your password"
                    value={values.confirm}
                    onChange={(event) => updateField("confirm", event.target.value)}
                    aria-invalid={Boolean(fieldErrors.confirm)}
                    aria-describedby={fieldErrors.confirm ? "confirm-message" : undefined}
                  />
                </Field>
              )}

              <button type="submit" className="btn-primary" disabled={submitting}>
                {submitting && <Spinner />}
                {copy.submit}
              </button>
            </form>
          </>
        )}
      </main>
    </div>
  );
}

function Field({ id, label, error, hint, children }) {
  const message = error || hint;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {message && (
        <p
          id={`${id}-message`}
          className={error ? "field-message field-message--error" : "field-message"}
        >
          {error && <AlertIcon size={14} />}
          {message}
        </p>
      )}
    </div>
  );
}
