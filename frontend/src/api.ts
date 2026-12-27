export interface KB {
  id: number;
  name: string;
  role: "owner" | "editor" | "viewer";
}
export interface Account {
  username: string;
  knowledge_bases: KB[];
  access_token?: string;
}
export interface Source {
  index: number;
  filename: string;
  page: number | null;
  text: string;
}
export interface Step {
  tool: string;
  summary: string;
  duration_ms: number;
  status: string;
}
export interface Result {
  answer: string;
  trace: Step[];
  sources: Source[];
  citation_status: string;
}
export interface Turn {
  question: string;
  result: Result;
}
export interface Conversation {
  id: string;
  title: string;
}
export interface Doc {
  uploaded_by: string;
  uploaded_at: string | null;
  created_at: string;
  filename: string;
  document_id: string;
  chunk_count: number;
  chunking_strategy: string;
}
export interface Job {
  id: number;
  status: string;
  error_message: string | null;
}
export const key = "rag_access_token";
export class DuplicateUpload extends Error {}
async function request(path: string, options: RequestInit) {
  const headers = new Headers(options.headers);
  const token = sessionStorage.getItem(key);
  if (token) headers.set("Authorization", "Bearer " + token);
  const r = await fetch(path, { ...options, headers });
  if (!r.ok) {
    if (r.status === 401 && token && sessionStorage.getItem(key) === token) {
      sessionStorage.removeItem(key);
      location.reload();
    }
    const detail = (await r.json().catch(() => ({}))).detail;
    if (path === "/documents/upload" && r.status === 409)
      throw new DuplicateUpload(detail);
    throw Error(
      typeof detail === "string"
        ? detail
        : r.status === 422
          ? "请核对表单内容和长度"
          : "请求失败 " + r.status,
    );
  }
  return r;
}
function post(data: unknown): RequestInit {
  return data instanceof FormData
    ? { method: "POST", body: data }
    : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      };
}
export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
): Promise<T> {
  const r = await request(
    path,
    body === undefined
      ? { method }
      : { ...post(body), method: method ?? "POST" },
  );
  return r.status === 204 ? (undefined as T) : await r.json();
}
type Packet =
  | { type: "start" | "delta" | "error"; data: string }
  | { type: "step"; data: Step }
  | { type: "done"; data: Result };
export async function stream(
  path: string,
  body: unknown,
  signal: AbortSignal,
  update: (p: Packet) => void,
) {
  const r = await request(path, { ...post(body), signal });
  const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "",
    done = false;
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += chunk.value;
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop()!;
      for (const frame of frames) {
        if (!frame.startsWith("data:")) continue;
        const packet: Packet = JSON.parse(frame.slice(5));
        if (packet.type === "error") throw Error(packet.data);
        if (packet.type === "done") done = true;
        update(packet);
      }
    }
    if (!done) throw Error("连接中断，请重新打开会话确认结果");
  } finally {
    await reader.cancel();
  }
}
