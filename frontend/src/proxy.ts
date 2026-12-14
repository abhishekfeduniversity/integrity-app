import { NextResponse, type NextRequest } from "next/server";

// Coarse gate only: the API enforces authentication and authorisation on every request.
export function proxy(request: NextRequest) {
  if (!request.cookies.has("fu_session")) {
    const url = new URL("/login", request.url);
    if (request.nextUrl.pathname !== "/") url.searchParams.set("next", request.nextUrl.pathname);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|login|_next|brand|favicon.ico).*)"],
};
