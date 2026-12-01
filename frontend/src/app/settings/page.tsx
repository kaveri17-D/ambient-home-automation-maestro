"use client";

import React from "react";
import { RefreshCw, Server } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export default function SettingsPage() {
  const { health, user, wsConnected, refreshAll } = useAmbient();

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Server className="h-4 w-4 text-primary" />
              System Health & Integration Status
            </CardTitle>
            <CardDescription>
              Live FastAPI, PostgreSQL, Redis, Mosquitto MQTT, Simulator & Gemini Layer readiness
            </CardDescription>
          </div>
          <Button size="sm" variant="outline" onClick={() => void refreshAll()}>
            <RefreshCw className="h-4 w-4" />
            Refresh
          </Button>
        </CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {health &&
            Object.entries(health.services).map(([svc, state]) => (
              <div
                key={svc}
                className="flex items-center justify-between rounded-lg border border-border/70 bg-background/50 p-3 text-xs"
              >
                <span className="font-semibold uppercase">{svc}</span>
                <Badge
                  variant={
                    state === "connected" || state === "running" || state === "configured"
                      ? "success"
                      : "warning"
                  }
                >
                  {state}
                </Badge>
              </div>
            ))}
          <div className="flex items-center justify-between rounded-lg border border-border/70 bg-background/50 p-3 text-xs">
            <span className="font-semibold uppercase">WEBSOCKET</span>
            <Badge variant={wsConnected ? "success" : "destructive"}>
              {wsConnected ? "connected" : "disconnected"}
            </Badge>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Account & ESP32 MQTT Contract</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          <p>
            Signed in as <strong className="text-foreground">{user?.full_name}</strong> ({user?.email})
          </p>
          <p>
            ESP32 Command Topic: <code>ambient/devices/&lt;hardware_id&gt;/command</code>
          </p>
          <p>
            ESP32 Telemetry Topic: <code>ambient/sensors/&lt;hardware_id&gt;/telemetry</code>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
