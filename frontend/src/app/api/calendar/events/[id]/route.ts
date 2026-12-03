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

export async function PATCH(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const session = await getServerSession(authOptions);
  if (!session?.user?.email) {
    return NextResponse.json(
      { detail: "Please sign in with Google to edit events." },
      { status: 401 }
    );
  }

  const { id } = await context.params;
  const body = await req.json();
  const payload = {
    ...body,
    user_email: session.user.email.toLowerCase(),
    user_name: session.user.name ?? body.user_name,
    source: "web",
  };

  try {
    const res = await fetch(`${backendUrl()}/events/${encodeURIComponent(id)}`, {
      method: "PATCH",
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

export async function DELETE(
  _req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const session = await getServerSession(authOptions);
  if (!session?.user?.email) {
    return NextResponse.json(
      { detail: "Please sign in with Google to delete events." },
      { status: 401 }
    );
  }

  const { id } = await context.params;
  const userEmail = encodeURIComponent(session.user.email.toLowerCase());

  try {
    const res = await fetch(
      `${backendUrl()}/events/${encodeURIComponent(id)}?user_email=${userEmail}`,
      {
        method: "DELETE",
        headers: backendHeaders(),
      }
    );
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json(
      { detail: `Unable to reach calendar backend: ${String(err)}` },
      { status: 502 }
    );
  }
}
