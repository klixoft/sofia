// Who may use the panel: SOFIA_ALLOWED_EMAILS, a comma- or space-separated list of addresses and whole
// domains ("anna@studio.com, @studio.com"). Empty = nobody.
export function allowed(email?: string | null): boolean {
  if (!email) return false;
  const e = email.trim().toLowerCase();
  return (process.env.SOFIA_ALLOWED_EMAILS ?? "")
    .split(/[\s,;]+/)
    .map((x) => x.trim().toLowerCase())
    .filter(Boolean)
    .some((x) => (x.startsWith("@") ? e.endsWith(x) : e === x));
}
