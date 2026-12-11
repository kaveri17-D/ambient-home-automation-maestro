"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";

import { useAmbient } from "@/components/providers/ambient-provider";
import { GoogleAuthSection } from "@/components/auth/google-auth-section";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ZivaOrb } from "@/components/voice-assistant/ziva-orb";

const registerSchema = z.object({
  fullName: z.string().min(2, "Enter your full name"),
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(6, "Password must be at least 6 characters"),
});

type RegisterForm = z.infer<typeof registerSchema>;

export default function RegisterPage() {
  const { register: registerAccount } = useAmbient();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterForm>({
    resolver: zodResolver(registerSchema),
  });

  const onSubmit = async (values: RegisterForm) => {
    setServerError(null);
    try {
      await registerAccount(values.email, values.fullName, values.password);
    } catch (err) {
      setServerError(err instanceof Error ? err.message : "Registration failed");
    }
  };

  return (
    <div className="ambient-ai-canvas ambient-starfield flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-md border-indigo-300/20 bg-[#0B0E1D]/90">
        <CardHeader className="space-y-3 text-center">
          <div className="mx-auto">
            <ZivaOrb size="md" />
          </div>
          <CardTitle className="text-xl text-white">Create Maestro Account</CardTitle>
          <CardDescription>Initialize your smart home automation workspace</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="fullName">Full Name</Label>
              <Input id="fullName" placeholder="Kaveri Doye" {...register("fullName")} />
              {errors.fullName && <p className="text-xs text-rose-400">{errors.fullName.message}</p>}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="email">Email</Label>
              <Input id="email" type="email" placeholder="you@example.com" {...register("email")} />
              {errors.email && <p className="text-xs text-rose-400">{errors.email.message}</p>}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="password">Password</Label>
              <Input id="password" type="password" placeholder="At least 6 characters" {...register("password")} />
              {errors.password && <p className="text-xs text-rose-400">{errors.password.message}</p>}
            </div>

            {serverError && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-300">
                {serverError}
              </div>
            )}

            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Creating workspace..." : "Create Account"}
            </Button>
          </form>
          <GoogleAuthSection returnTo="/register" />

          <p className="mt-4 text-center text-xs text-muted-foreground">
            Already registered?{" "}
            <Link href="/login" className="text-primary hover:underline">
              Sign in
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
