const BASE = process.env.NEXT_PUBLIC_DIALOGIX_API_URL ?? "http://localhost:8000/api/v1";
export async function api<T=never>(path:string, init?:RequestInit):Promise<T>{
  const workspace = typeof window!=="undefined" ? localStorage.getItem("dialogix_workspace") : null;
  const csrf = typeof document!=="undefined" ? document.cookie.split("; ").find(value=>value.startsWith("dialogix_csrf="))?.split("=").slice(1).join("=") : undefined;
  const response = await fetch(`${BASE}${path}`, {cache:"no-store", credentials:"include", headers:{"Content-Type":"application/json",...(workspace?{"X-Workspace-ID":workspace}:{}),...(csrf?{"X-CSRF-Token":decodeURIComponent(csrf)}:{}),...init?.headers},...init});
  if(!response.ok){ const value = await response.json().catch(()=>({detail:response.statusText})); throw new Error(typeof value.detail === "string" ? value.detail : JSON.stringify(value.detail)); }
  if(response.status===204) return undefined as T;
  return response.json();
}

export function saveSession(_token:string,workspaceId?:string){void _token;localStorage.removeItem("dialogix_token");if(workspaceId)localStorage.setItem("dialogix_workspace",workspaceId);else localStorage.removeItem("dialogix_workspace")}
export function clearSession(){localStorage.removeItem("dialogix_token");localStorage.removeItem("dialogix_workspace")}
