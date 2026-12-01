// Matches Supabase's default minimum. Keep in sync if the project setting changes.
export const MIN_PASSWORD_LENGTH = 6;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateCredentials({ email, password, confirm }, mode) {
  const errors = {};
  const trimmedEmail = email.trim();

  if (!trimmedEmail) {
    errors.email = "Enter your email address.";
  } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
    errors.email = "Enter a valid email address.";
  }

  if (!password) {
    errors.password = mode === "login" ? "Enter your password." : "Create a password.";
  } else if (mode === "signup" && password.length < MIN_PASSWORD_LENGTH) {
    errors.password = `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`;
  }

  if (mode === "signup") {
    if (!confirm) {
      errors.confirm = "Confirm your password.";
    } else if (confirm !== password) {
      errors.confirm = "Passwords don't match.";
    }
  }

  return errors;
}
