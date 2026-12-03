import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  const backendUrl = (process.env.BACKEND_API_URL || "http://localhost:8000").replace(/\/$/, "");
  const body = await req.json();

  try {
    const res = await fetch(`${backendUrl}/events/check-conflict`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${process.env.BACKEND_API_KEY || ""}`,
      },
      body: JSON.stringify(body),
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
