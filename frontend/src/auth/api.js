import { post } from "../api/client.js";

export function login(email, password) {
  return post("/auth/login", { body: { email, password } });
}

export function signup(email, password) {
  return post("/auth/signup", { body: { email, password } });
}

export function refresh(refreshToken) {
  return post("/auth/refresh", { body: { refresh_token: refreshToken } });
}

export function logout(accessToken) {
  return post("/auth/logout", { token: accessToken });
}
