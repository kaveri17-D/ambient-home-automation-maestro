"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";

const OAUTH_ERROR_MESSAGES: Record<string, string> = {
  access_denied: "Google sign-in was cancelled before completion.",
  email_unverified: "Your Google email address must be verified before signing in to Ziva.",
  account_conflict: "This email is already linked to a different Google account.",
  account_inactive: "This Ziva account is currently inactive.",
  invalid_state: "Your Google sign-in session expired or failed security verification. Please try again.",
  invalid_id_token: "Google identity verification failed. Please try signing in again.",
  token_exchange_failed: "Google authorization expired before completion. Please try again.",
  provider_unavailable: "Google authentication servers could not be reached. Please try again shortly.",
  provider_error: "Google returned an authentication error. Please try again.",
  google_not_configured:
    "Google sign-in is not configured on this server yet. Use email & password or set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.",
};

function GoogleLogoIcon() {
  return (
    <svg className="h-[18px] w-[18px] shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-8.97Z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
      />
      <path
        fill="#FBBC05"
        d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
      />
    </svg>
  );
}

interface GoogleAuthSectionProps {
  returnTo: "/login" | "/register";
}

function GoogleAuthInner({ returnTo }: GoogleAuthSectionProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { completeTokenLogin } = useAmbient();

  const [exchanging, setExchanging] = useState(false);
  const [redirecting, setRedirecting] = useState(false);
  const [oauthError, setOauthError] = useState<string | null>(null);
  const exchangedRef = useRef(false);

  const oauthParam = searchParams.get("oauth");
  const oauthErrorParam = searchParams.get("oauth_error");

  useEffect(() => {
    if (oauthErrorParam) {
      setOauthError(
        OAUTH_ERROR_MESSAGES[oauthErrorParam] ??
          "Google sign-in could not be completed. Please try again."
      );
      router.replace(returnTo);
      return;
    }

    if (oauthParam !== "success" || exchangedRef.current) {
      return;
    }
    exchangedRef.current = true;

    let active = true;
    async function finalizeGoogleLogin() {
      setExchanging(true);
      setOauthError(null);
      try {
        const tokenResponse = await api.exchangeGoogleOAuth();
        if (!active) return;
        await completeTokenLogin(tokenResponse);
      } catch (err) {
        if (!active) return;
        setOauthError(
          err instanceof ApiError
            ? err.message
            : "Could not complete Google sign-in. Please try again."
        );
        router.replace(returnTo);
      } finally {
        if (active) {
          setExchanging(false);
        }
      }
    }

    void finalizeGoogleLogin();
    return () => {
      active = false;
    };
  }, [completeTokenLogin, oauthErrorParam, oauthParam, returnTo, router]);

  const handleGoogleContinue = async () => {
    if (redirecting || exchanging) return;
    setOauthError(null);
    setRedirecting(true);
    try {
      const status = await api.getGoogleAuthStatus();
      if (!status.enabled) {
        setOauthError(OAUTH_ERROR_MESSAGES.google_not_configured);
        setRedirecting(false);
        return;
      }
      window.location.assign(api.getGoogleLoginRedirectUrl(returnTo));
    } catch (err) {
      setOauthError(
        err instanceof ApiError
          ? err.message
          : "Unable to initiate Google sign-in. Please try again."
      );
      setRedirecting(false);
    }
  };

  const busy = redirecting || exchanging;

  return (
    <div className="space-y-4 pt-4">
      <div className="relative flex items-center justify-center">
        <div className="absolute inset-0 flex items-center" aria-hidden="true">
          <span className="w-full border-t border-white/12" />
        </div>
        <span className="relative bg-[#0B0E1D] px-3 text-[11px] font-medium tracking-wider text-muted-foreground uppercase">
          OR
        </span>
      </div>

      {oauthError && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-red-200"
        >
          {oauthError}
        </div>
      )}

      <Button
        type="button"
        variant="outline"
        disabled={busy}
        onClick={() => void handleGoogleContinue()}
        className="w-full h-10 gap-3 rounded-lg border-slate-300/80 bg-white font-medium text-[#1F1F1F] shadow-sm transition hover:bg-slate-100 hover:text-[#1F1F1F] disabled:opacity-70"
      >
        {busy ? <Loader2 className="h-4 w-4 animate-spin text-[#4285F4]" /> : <GoogleLogoIcon />}
        <span>
          {exchanging
            ? "Completing Google sign-in..."
            : redirecting
              ? "Redirecting to Google..."
              : "Continue with Google"}
        </span>
      </Button>
    </div>
  );
}

export function GoogleAuthSection({ returnTo }: GoogleAuthSectionProps) {
  return (
    <Suspense
      fallback={
        <div className="space-y-4 pt-4">
          <div className="relative flex items-center justify-center">
            <div className="absolute inset-0 flex items-center" aria-hidden="true">
              <span className="w-full border-t border-white/12" />
            </div>
            <span className="relative bg-[#0B0E1D] px-3 text-[11px] font-medium tracking-wider text-muted-foreground uppercase">
              OR
            </span>
          </div>
          <Button
            type="button"
            variant="outline"
            disabled
            className="w-full h-10 gap-3 rounded-lg border-slate-300/80 bg-white/80 font-medium text-[#1F1F1F]"
          >
            <GoogleLogoIcon />
            <span>Continue with Google</span>
          </Button>
        </div>
      }
    >
      <GoogleAuthInner returnTo={returnTo} />
    </Suspense>
  );
}
