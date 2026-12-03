import { NextRequest, NextResponse } from "next/server";
import { getServerSession } from "next-auth";
import { authOptions } from "@/lib/auth";

export const dynamic = "force-dynamic";

function backendUrl() {
  return (process.env.BACKEND_API_URL || "http://localhost:8000").replace(/\/$/, "");
}

function backendHeaders() {
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${process.env.BACKEND_API_KEY || ""}`,
  };
}

export async function GET(req: NextRequest) {
  const { searchParams } = new URL(req.url);
  const qs = searchParams.toString();
  try {
    const res = await fetch(`${backendUrl()}/events${qs ? `?${qs}` : ""}`, {
      headers: backendHeaders(),
      cache: "no-store",
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json(
      { detail: `Unable to reach calendar backend: ${String(err)}` },
      { status: 502 }
    );
  }
}

export async function POST(req: NextRequest) {
  const session = await getServerSession(authOptions);
  if (!session?.user?.email) {
    return NextResponse.json(
      { detail: "Please sign in with Google to schedule events." },
      { status: 401 }
    );
  }

  const body = await req.json();
  const payload = {
    ...body,
    user_email: session.user.email.toLowerCase(),
    user_name: session.user.name ?? body.user_name,
    source: "web",
  };

  try {
    const res = await fetch(`${backendUrl()}/events`, {
      method: "POST",
      headers: backendHeaders(),
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json(
      { detail: `Unable to reach calendar backend: ${String(err)}` },
      { status: 502 }
    );
  }
}
