import { MIN_PASSWORD_LENGTH } from "./validation.js";

// Sign-up is hidden unless VITE_ALLOW_SIGNUP=true, for private deployments.
export const SIGNUPS_OPEN = import.meta.env.VITE_ALLOW_SIGNUP === "true";

/**
 * Maps a backend auth error to what the form shows.
 * Returns { message, field?, action? }: `field` attaches the message to an input,
 * `action` adds a link that switches the form to another mode.
 */
export function describeAuthError(error) {
  switch (error.code) {
    // Supabase deliberately returns the same error for an unknown email and a
    // wrong password, so the two cases cannot be told apart here.
    case "invalid_credentials":
      return {
        message: "Incorrect email or password.",
        action: SIGNUPS_OPEN ? { label: "Don't have an account? Sign up", mode: "signup" } : undefined,
      };
    case "email_not_confirmed":
      return {
        message: "Confirm your email before logging in. Check your inbox for the link we sent.",
      };
    case "user_already_exists":
    case "email_exists":
      return {
        message: "An account with this email already exists.",
        action: { label: "Log in instead", mode: "login" },
      };
    case "weak_password":
      return {
        field: "password",
        message:
          error.message || `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`,
      };
    case "email_address_invalid":
    case "validation_failed":
      return { field: "email", message: "Enter a valid email address." };
    case "over_email_send_rate_limit":
      return {
        message: "Too many confirmation emails have been sent. Wait a few minutes and try again.",
      };
    case "over_request_rate_limit":
      return { message: "Too many attempts. Wait a moment and try again." };
    case "signup_disabled":
      return { message: "New sign-ups are currently turned off." };
    case "network_error":
      return { message: "Can't reach the server. Check your connection and try again." };
    case "auth_unavailable":
      return { message: "Sign-in is temporarily unavailable. Try again in a moment." };
    default:
      return { message: error.message || "Something went wrong. Please try again." };
  }
}
