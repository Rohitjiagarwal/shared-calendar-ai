import type { NextAuthOptions } from "next-auth";
import GoogleProvider from "next-auth/providers/google";

async function syncTokenToBackend(params: {
  email: string;
  name?: string | null;
  picture?: string | null;
  access_token: string;
  refresh_token?: string;
  expires_at?: number;
  scope?: string;
}) {
  const backendUrl = process.env.BACKEND_API_URL?.replace(/\/$/, "");
  const apiKey = process.env.BACKEND_API_KEY;
  if (!backendUrl || !apiKey) return;

  try {
    await fetch(`${backendUrl}/auth/sync-token`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${apiKey}`,
      },
      body: JSON.stringify(params),
    });
  } catch (error) {
    console.error("Failed syncing OAuth token to backend:", error);
  }
}

export const authOptions: NextAuthOptions = {
  providers: [
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID ?? "",
      clientSecret: process.env.GOOGLE_CLIENT_SECRET ?? "",
      authorization: {
        params: {
          scope:
            "openid email profile https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.readonly",
          access_type: "offline",
          prompt: "consent",
        },
      },
    }),
  ],
  secret: process.env.NEXTAUTH_SECRET,
  session: {
    strategy: "jwt",
  },
  callbacks: {
    async jwt({ token, account, user }) {
      if (account && account.access_token && (user?.email || token.email)) {
        const email = (user?.email ?? token.email ?? "").toLowerCase();
        await syncTokenToBackend({
          email,
          name: user?.name ?? token.name,
          picture: user?.image ?? token.picture,
          access_token: account.access_token,
          refresh_token: account.refresh_token,
          expires_at: account.expires_at,
          scope: account.scope,
        });
      }
      return token;
    },
    async session({ session, token }) {
      if (session.user && token.email) {
        session.user.email = token.email;
      }
      return session;
    },
  },
};
