export function getSafeRedirect(path: string | null | undefined): string | null {
  if (!path || !path.startsWith("/") || path.startsWith("//")) return null;
  return path;
}

export function loginPathWithRedirect(redirect?: string | null): string {
  const safe = getSafeRedirect(redirect);
  return safe ? `/login?redirect=${encodeURIComponent(safe)}` : "/login";
}

export function signupPathWithRedirect(redirect?: string | null): string {
  const safe = getSafeRedirect(redirect);
  return safe ? `/signup?redirect=${encodeURIComponent(safe)}` : "/signup";
}
