import { NextResponse, type NextRequest } from "next/server";

// Must match COOKIE_NAME on the API (app/config.py: cookie_name).
const SESSION_COOKIE = "rfy_session";
const PUBLIC = ["/login", "/signup", "/forgot-password"];
// Readable signed in or out: email links may be opened on a device that is (or isn't) signed in.
const OPEN = ["/privacy", "/reset-password", "/verify-email"];

/** Fast redirect for signed-out visitors. The API still checks the token on every request. */
export function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;
  if (OPEN.includes(pathname)) return NextResponse.next();
  const signedIn = req.cookies.has(SESSION_COOKIE);
  const isPublic = PUBLIC.some((p) => pathname === p || pathname.startsWith(`${p}/`));

  if (!signedIn && !isPublic) {
    const url = new URL("/login", req.url);
    if (pathname !== "/") url.searchParams.set("next", pathname);
    return NextResponse.redirect(url);
  }
  if (signedIn && (isPublic || pathname === "/")) {
    return NextResponse.redirect(new URL("/dashboard", req.url));
  }
  return NextResponse.next();
}

export const config = {
  // Skip API proxy, Next internals and static files.
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico|sw.js|.*\\.(?:png|svg|ico|webmanifest|txt|js|html)$).*)"],
};
