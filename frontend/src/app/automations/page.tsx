"use client";

import React, { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Play, Trash2 } from "lucide-react";
import { z } from "zod";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api";

const ruleSchema = z.object({
  name: z.string().min(2, "Rule name required"),
  description: z.string().optional(),
  sensor_id: z.coerce.number().min(1, "Select a sensor"),
  operator: z.enum(["gt", "gte", "lt", "lte", "eq", "neq"]),
  threshold: z.coerce.number(),
  device_id: z.coerce.number().min(1, "Select a device"),
  target_on: z.enum(["true", "false"]),
  cooldown_seconds: z.coerce.number().min(0).max(3600),
});

type RuleForm = z.infer<typeof ruleSchema>;

export default function AutomationsPage() {
  const { sensors, devices, rules, executions, refreshAll } = useAmbient();
  const [err, setErr] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    setValue,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<RuleForm>({
    resolver: zodResolver(ruleSchema),
    defaultValues: {
      name: "",
      description: "",
      sensor_id: sensors[0]?.id ?? 0,
      operator: "gt",
      threshold: 28,
      device_id: devices[0]?.id ?? 0,
      target_on: "true",
      cooldown_seconds: 30,
    },
  });

  const curSensor = watch("sensor_id");
  const curDevice = watch("device_id");
  useEffect(() => {
    if (sensors.length > 0 && !sensors.some((s) => s.id === Number(curSensor))) {
      setValue("sensor_id", sensors[0].id);
    }
  }, [sensors, curSensor, setValue]);
  useEffect(() => {
    if (devices.length > 0 && !devices.some((d) => d.id === Number(curDevice))) {
      setValue("device_id", devices[0].id);
    }
  }, [devices, curDevice, setValue]);

  const onCreate = async (values: RuleForm) => {
    setErr(null);
    try {
      await api.createRule({
        name: values.name,
        description: values.description || "",
        is_enabled: true,
        trigger_type: "sensor",
        conditions: [
          {
            kind: "sensor",
            sensor_id: values.sensor_id,
            operator: values.operator,
            threshold: values.threshold,
          },
        ],
        actions: [
          {
            device_id: values.device_id,
            is_on: values.target_on === "true",
            state_payload: {},
            notify_message: `Rule "${values.name}" executed.`,
          },
        ],
        cooldown_seconds: values.cooldown_seconds,
        priority: 6,
        respect_manual_override: true,
      });
      reset({
        name: "",
        description: "",
        sensor_id: values.sensor_id,
        operator: "gt",
        threshold: 28,
        device_id: values.device_id,
        target_on: "true",
        cooldown_seconds: 30,
      });
      await refreshAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to create rule");
    }
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Create Ambient Automation Rule</CardTitle>
          <CardDescription>
            Define sensor-triggered conditions and automated device actions
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onCreate)} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1">
              <Label htmlFor="rule-name">Rule Name</Label>
              <Input id="rule-name" placeholder="Cool Living Room on Heat" {...register("name")} />
              {errors.name && <p className="text-xs text-rose-400">{errors.name.message}</p>}
            </div>

            <div className="space-y-1">
              <Label htmlFor="rule-desc">Description</Label>
              <Input id="rule-desc" placeholder="Optional rule note" {...register("description")} />
            </div>

            <div className="space-y-1">
              <Label htmlFor="rule-sensor">IF Sensor</Label>
              <select
                id="rule-sensor"
                {...register("sensor_id")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                {sensors.length === 0 ? (
                  <option value={0}>No sensors yet</option>
                ) : (
                  sensors.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.unit})
                    </option>
                  ))
                )}
              </select>
            </div>

            <div className="space-y-1">
              <Label htmlFor="rule-op">Operator</Label>
              <select
                id="rule-op"
                {...register("operator")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                <option value="gt">Greater than (&gt;)</option>
                <option value="gte">Greater or equal (&ge;)</option>
                <option value="lt">Less than (&lt;)</option>
                <option value="lte">Less or equal (&le;)</option>
                <option value="eq">Equals (=)</option>
                <option value="neq">Not equal (&ne;)</option>
              </select>
            </div>

            <div className="space-y-1">
              <Label htmlFor="rule-thresh">Threshold Value</Label>
              <Input id="rule-thresh" type="number" step="0.1" {...register("threshold")} />
            </div>

            <div className="space-y-1">
              <Label htmlFor="rule-device">THEN Device</Label>
              <select
                id="rule-device"
                {...register("device_id")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                {devices.length === 0 ? (
                  <option value={0}>No devices yet</option>
                ) : (
                  devices.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))
                )}
              </select>
            </div>

            <div className="space-y-1">
              <Label htmlFor="rule-action">Action</Label>
              <select
                id="rule-action"
                {...register("target_on")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                <option value="true">Turn ON</option>
                <option value="false">Turn OFF</option>
              </select>
            </div>

            <div className="space-y-1">
              <Label htmlFor="rule-cd">Cooldown (sec)</Label>
              <Input id="rule-cd" type="number" {...register("cooldown_seconds")} />
            </div>

            <div className="flex items-end sm:col-span-2 lg:col-span-4">
              <Button
                type="submit"
                className="w-full sm:w-auto"
                disabled={isSubmitting || sensors.length === 0 || devices.length === 0}
              >
                {isSubmitting ? "Saving..." : "Create Rule"}
              </Button>
            </div>
          </form>
          {(sensors.length === 0 || devices.length === 0) && (
            <p className="mt-2 text-xs text-amber-300">
              Add at least one sensor and one device before creating sensor-triggered rules.
            </p>
          )}
          {err && <p role="alert" className="mt-2 text-xs text-rose-400">{err}</p>}
        </CardContent>
      </Card>

      {rules.length === 0 ? (
        <Card>
          <CardContent className="p-6 text-center text-xs text-slate-400">
            No automation rules defined yet.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {rules.map((rule) => (
            <Card key={rule.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-2">
                <div>
                  <CardTitle className="flex flex-wrap items-center gap-2">
                    {rule.name}
                    <Badge variant="secondary">Priority {rule.priority}</Badge>
                  </CardTitle>
                  <CardDescription className="mt-1">{rule.description || rule.trigger_type}</CardDescription>
                </div>
                <Switch
                  checked={rule.is_enabled}
                  aria-label={`Toggle rule ${rule.name}`}
                  onCheckedChange={async () => {
                    setErr(null);
                    try {
                      await api.toggleRule(rule.id);
                      await refreshAll();
                    } catch (e) {
                      setErr(e instanceof Error ? e.message : "Failed to toggle rule");
                    }
                  }}
                />
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="rounded-lg border border-border/60 bg-background/50 p-2.5 text-xs text-muted-foreground">
                  Cooldown: {rule.cooldown_seconds}s · Respect Manual Override:{" "}
                  {rule.respect_manual_override ? "Yes" : "No"}
                </div>
                <div className="flex items-center justify-between">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={async () => {
                      setErr(null);
                      try {
                        await api.runRule(rule.id);
                        await refreshAll();
                      } catch (e) {
                        setErr(e instanceof Error ? e.message : "Failed to run rule");
                      }
                    }}
                  >
                    <Play className="h-3.5 w-3.5" />
                    Test Run
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Delete rule ${rule.name}`}
                    onClick={async () => {
                      if (typeof window !== "undefined" && !window.confirm(`Delete rule "${rule.name}"?`)) {
                        return;
                      }
                      setErr(null);
                      try {
                        await api.deleteRule(rule.id);
                        await refreshAll();
                      } catch (e) {
                        setErr(e instanceof Error ? e.message : "Failed to delete rule");
                      }
                    }}
                  >
                    <Trash2 className="h-4 w-4 text-muted-foreground" />
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Execution History</CardTitle>
          <CardDescription>Complete audit trail of automation rule evaluations</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {executions.length === 0 ? (
            <p className="text-xs text-muted-foreground">No executions recorded yet.</p>
          ) : (
            executions.map((ex) => {
              const ruleName = rules.find((r) => r.id === ex.rule_id)?.name || `Rule #${ex.rule_id}`;
              return (
                <div
                  key={ex.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-background/50 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-semibold">{ruleName}</span>
                    <span className="ml-2 text-muted-foreground">
                      {ex.actions_taken.length} action(s)
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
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
