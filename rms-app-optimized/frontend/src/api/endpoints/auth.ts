import { api, tokenStore } from "../client";

export interface AuthUser {
  user_id: string;
  full_name: string;
  email: string;
  role: string;
  designation?: string | null;
  photo_icon_url?: string | null; // small avatar shown throughout the app
  photo_url?: string | null;      // larger picture for the profile page
}

export interface LoginResult {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

interface Envelope<T> {
  success: boolean;
  data: T;
}

export async function login(email: string, password: string): Promise<LoginResult> {
  const resp = await api.post<Envelope<LoginResult>>("/auth/login", { email, password });
  return resp.data.data;
}

export async function fetchMe(): Promise<AuthUser> {
  const resp = await api.get<Envelope<AuthUser>>("/auth/me");
  return resp.data.data;
}

export async function changePassword(current_password: string, new_password: string): Promise<void> {
  const resp = await api.post<Envelope<{ access_token: string }>>("/auth/change-password", { current_password, new_password });
  // The old token stopped working with the old password; keep this device signed in.
  tokenStore.set(resp.data.data.access_token);
}

export async function requestPasswordReset(email: string): Promise<void> {
  await api.post("/auth/forgot-password", { email });
}

export async function resetPassword(token: string, new_password: string): Promise<void> {
  await api.post("/auth/reset-password", { token, new_password });
}
