// Every page needs a signed-in team member; the API routes check again themselves.
// Left out: the sign-in pages, and /api/upload (Vercel Blob calls it back without a session; the route
// itself checks the member before it lets a file in), and /api/shot (Sofia sends the banner pictures with her key).
export { auth as proxy } from "@/auth";

export const config = {
  matcher: ["/((?!api/auth|api/upload|api/shot|_next/static|_next/image|favicon.ico).*)"],
};
