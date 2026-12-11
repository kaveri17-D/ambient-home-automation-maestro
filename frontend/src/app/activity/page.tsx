"use client";

import React, { useState } from "react";
import { CheckCheck } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";

export default function ActivityPage() {
  const { notifications, executions, rules, refreshAll } = useAmbient();
  const [err, setErr] = useState<string | null>(null);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle>Notifications &amp; Safety Alerts</CardTitle>
            <CardDescription>Events emitted by NotificationAgent, SafetyMonitoringAgent &amp; Rules</CardDescription>
          </div>
          <Button
            size="sm"
            variant="outline"
            disabled={notifications.every((n) => n.is_read)}
            onClick={async () => {
              setErr(null);
              try {
                await api.markAllRead();
                await refreshAll();
              } catch (e) {
                setErr(e instanceof Error ? e.message : "Failed to mark all notifications read");
              }
            }}
          >
            <CheckCheck className="h-4 w-4" />
            Mark All Read
          </Button>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {err && <p role="alert" className="text-xs text-rose-400">{err}</p>}
          {notifications.length === 0 ? (
            <p className="text-xs text-muted-foreground">No notifications recorded.</p>
          ) : (
            notifications.map((n) => (
              <div
                key={n.id}
                className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-xs ${
                  n.is_read ? "border-border/50 bg-background/30 opacity-75" : "border-primary/40 bg-primary/5"
                }`}
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{n.title}</span>
                    <Badge
                      variant={
                        n.severity === "critical" || n.severity === "high"
                          ? "destructive"
                          : "secondary"
                      }
                    >
                      {n.severity}
                    </Badge>
                    <Badge variant="default">{n.source_agent}</Badge>
                  </div>
                  <p className="mt-1 text-muted-foreground">{n.message}</p>
                </div>
                {!n.is_read && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      setErr(null);
                      try {
                        await api.markRead(n.id);
                        await refreshAll();
                      } catch (e) {
                        setErr(e instanceof Error ? e.message : "Failed to mark notification read");
                      }
                    }}
                  >
                    Mark read
                  </Button>
                )}
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Automation Execution Log</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {executions.length === 0 ? (
            <p className="text-xs text-muted-foreground">No automation executions recorded yet.</p>
          ) : (
            executions.map((ex) => {
              const ruleName = rules.find((r) => r.id === ex.rule_id)?.name || `Rule #${ex.rule_id}`;
              return (
                <div
                  key={ex.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-background/50 px-3 py-2 text-xs"
                >
                  <span>
                    <strong>{ruleName}</strong> · {ex.actions_taken.length} action(s)
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={ex.status === "executed" ? "success" : "warning"}>
                      {ex.status}
                    </Badge>
                    <span className="text-muted-foreground">
                      {new Date(ex.executed_at).toLocaleString()}
                    </span>
                  </div>
                </div>
              );
            })
          )}
        </CardContent>
      </Card>
    </div>
  );
}
