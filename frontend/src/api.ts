import { fetchAuthSession } from "aws-amplify/auth";
import { API_ENDPOINT } from "./config";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public raw: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function authHeader(): Promise<Record<string, string>> {
  const { tokens } = await fetchAuthSession();
  return { Authorization: `Bearer ${tokens?.idToken?.toString()}` };
}

async function parseError(res: Response): Promise<never> {
  const raw = await res.text();
  let msg = `Error ${res.status}`;
  try {
    const j = JSON.parse(raw);
    msg = j.error ?? j.message ?? j.detail ?? msg;
  } catch {
    if (raw && raw.length < 200) msg = raw;
  }
  throw new ApiError(res.status, msg, raw);
}

export async function apiGet<T = any>(path: string): Promise<T> {
  const res = await fetch(`${API_ENDPOINT}${path}`, { headers: await authHeader() });
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function apiPost<T = any>(path: string, body?: any): Promise<T> {
  const res = await fetch(`${API_ENDPOINT}${path}`, {
    method: "POST",
    headers: { ...(await authHeader()), "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function uploadToS3(url: string, file: File): Promise<void> {
  const res = await fetch(url, {
    method: "PUT",
    headers: { "Content-Type": "application/pdf" },
    body: file,
  });
  if (!res.ok) throw new Error(`No se pudo subir "${file.name}" (${res.status})`);
}
