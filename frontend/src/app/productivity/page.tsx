"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlarmClock, BellRing, CheckCircle2, Circle, ListTodo, RefreshCw, Timer, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api";
import type { ProductivityOverview } from "@/types/ambient";

function formatRemaining(endsAtIso: string, status: string, nowMs: number): string {
  if (status !== "running") return status;
  const diffSec = Math.max(0, Math.floor((new Date(endsAtIso).getTime() - nowMs) / 1000));
  if (diffSec === 0) return "Done";
  const mins = Math.floor(diffSec / 60);
  const secs = diffSec % 60;
  return `${mins}m ${secs.toString().padStart(2, "0")}s`;
}

export default function ProductivityPage() {
  const [data, setData] = useState<ProductivityOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const [remTitle, setRemTitle] = useState("");
  const [remDue, setRemDue] = useState("");
  const [alarmLabel, setAlarmLabel] = useState("");
  const [alarmTime, setAlarmTime] = useState("07:00");
  const [timerLabel, setTimerLabel] = useState("Tea Timer");
  const [timerMins, setTimerMins] = useState("5");
  const [taskTitle, setTaskTitle] = useState("");
  const [taskPriority, setTaskPriority] = useState<"low" | "medium" | "high">("medium");

  const load = useCallback(async () => {
    setErr(null);
    try {
      const res = await api.getProductivity();
      setData(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load productivity items");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white">Ziva Reminders, Alarms, Timers &amp; Tasks</h2>
          <p className="text-xs text-slate-400">
            Synced directly with Neon PostgreSQL &amp; Ziva AI tools (&quot;Remind me...&quot;, &quot;Set alarm...&quot;, &quot;Add task...&quot;)
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void load()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {err && (
        <div role="alert" className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
          {err}
        </div>
      )}

      {loading ? (
        <Card>
          <CardContent className="p-6 text-center text-xs text-slate-400">Loading productivity items...</CardContent>
        </Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Reminders */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <BellRing className="h-4 w-4 text-sky-400" />
                Reminders ({data?.reminders.length ?? 0})
              </CardTitle>
              <CardDescription>Manage personal reminders</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!remTitle.trim()) return;
                  setErr(null);
                  try {
                    await api.createReminder({ title: remTitle.trim(), due_at: remDue.trim() || null });
                    setRemTitle("");
                    setRemDue("");
                    await load();
                  } catch (e2) {
                    setErr(e2 instanceof Error ? e2.message : "Failed to create reminder");
                  }
                }}
                className="flex flex-wrap gap-2"
              >
                <Input
                  aria-label="Reminder title"
                  placeholder="Check hallway lights..."
                  value={remTitle}
                  onChange={(e) => setRemTitle(e.target.value)}
                  className="min-w-[160px] flex-1"
                />
                <Input
                  aria-label="Reminder due time"
                  placeholder="8:00 PM"
                  value={remDue}
                  onChange={(e) => setRemDue(e.target.value)}
                  className="w-28"
                />
                <Button type="submit" size="sm" disabled={!remTitle.trim()}>
                  Add
                </Button>
              </form>

              {!data || data.reminders.length === 0 ? (
                <p className="text-xs text-muted-foreground">No reminders yet.</p>
              ) : (
                <div className="space-y-2">
                  {data.reminders.map((r) => (
                    <div
                      key={r.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs"
                    >
                      <button
                        type="button"
                        onClick={async () => {
                          await api.updateReminder(r.id, { is_completed: !r.is_completed });
                          await load();
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        {r.is_completed ? (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                        ) : (
                          <Circle className="h-4 w-4 shrink-0 text-slate-400" />
                        )}
                        <span className={r.is_completed ? "truncate line-through opacity-60" : "truncate text-white"}>
                          {r.title}
                        </span>
                        {r.due_at && <Badge variant="secondary">{r.due_at}</Badge>}
                      </button>
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label={`Delete reminder ${r.title}`}
                        onClick={async () => {
                          await api.deleteReminder(r.id);
                          await load();
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Tasks */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <ListTodo className="h-4 w-4 text-indigo-400" />
                Tasks ({data?.tasks.length ?? 0})
              </CardTitle>
              <CardDescription>Track home &amp; daily to-dos</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!taskTitle.trim()) return;
                  setErr(null);
                  try {
                    await api.createTask({ title: taskTitle.trim(), priority: taskPriority });
                    setTaskTitle("");
                    await load();
                  } catch (e2) {
                    setErr(e2 instanceof Error ? e2.message : "Failed to create task");
                  }
                }}
                className="flex flex-wrap gap-2"
              >
                <Input
                  aria-label="Task title"
                  placeholder="Replace living room bulb..."
                  value={taskTitle}
                  onChange={(e) => setTaskTitle(e.target.value)}
                  className="min-w-[160px] flex-1"
                />
                <select
                  aria-label="Task priority"
                  value={taskPriority}
                  onChange={(e) => setTaskPriority(e.target.value as "low" | "medium" | "high")}
                  className="h-10 rounded-lg border border-input bg-background/70 px-2.5 text-xs"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
                <Button type="submit" size="sm" disabled={!taskTitle.trim()}>
                  Add
                </Button>
              </form>

              {!data || data.tasks.length === 0 ? (
                <p className="text-xs text-muted-foreground">No tasks yet.</p>
              ) : (
                <div className="space-y-2">
                  {data.tasks.map((t) => (
                    <div
                      key={t.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs"
                    >
                      <button
                        type="button"
                        onClick={async () => {
                          await api.updateTask(t.id, { is_completed: !t.is_completed });
                          await load();
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        {t.is_completed ? (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                        ) : (
                          <Circle className="h-4 w-4 shrink-0 text-slate-400" />
                        )}
                        <span className={t.is_completed ? "truncate line-through opacity-60" : "truncate text-white"}>
                          {t.title}
                        </span>
                        <Badge variant={t.priority === "high" ? "destructive" : "secondary"}>
                          {t.priority}
                        </Badge>
                      </button>
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label={`Delete task ${t.title}`}
                        onClick={async () => {
                          await api.deleteTask(t.id);
                          await load();
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Alarms */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <AlarmClock className="h-4 w-4 text-amber-400" />
                Alarms ({data?.alarms.length ?? 0})
              </CardTitle>
              <CardDescription>Daily wake-up &amp; routine alarms</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  setErr(null);
                  try {
                    await api.createAlarm({
                      label: alarmLabel.trim() || "Morning Alarm",
                      time_of_day: alarmTime.trim() || "07:00",
                    });
                    setAlarmLabel("");
                    await load();
                  } catch (e2) {
                    setErr(e2 instanceof Error ? e2.message : "Failed to create alarm");
                  }
                }}
                className="flex flex-wrap gap-2"
              >
                <Input
                  aria-label="Alarm label"
                  placeholder="Wake Up"
                  value={alarmLabel}
                  onChange={(e) => setAlarmLabel(e.target.value)}
                  className="min-w-[130px] flex-1"
                />
                <Input
                  type="time"
                  aria-label="Alarm time"
                  value={alarmTime}
                  onChange={(e) => setAlarmTime(e.target.value)}
                  className="w-32"
                />
                <Button type="submit" size="sm">
                  Set Alarm
                </Button>
              </form>

              {!data || data.alarms.length === 0 ? (
                <p className="text-xs text-muted-foreground">No alarms configured.</p>
              ) : (
                <div className="space-y-2">
                  {data.alarms.map((a) => (
                    <div
                      key={a.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-white">{a.time_of_day}</span>
                        <span className="text-slate-300">{a.label}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <Switch
                          checked={a.is_enabled}
                          aria-label={`Toggle alarm ${a.label}`}
                          onCheckedChange={async (checked) => {
                            await api.updateAlarm(a.id, { is_enabled: checked });
                            await load();
                          }}
                        />
                        <Button
                          size="icon"
                          variant="ghost"
                          aria-label={`Delete alarm ${a.label}`}
                          onClick={async () => {
                            await api.deleteAlarm(a.id);
                            await load();
                          }}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Timers */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <Timer className="h-4 w-4 text-emerald-400" />
                Countdown Timers ({data?.timers.length ?? 0})
              </CardTitle>
              <CardDescription>Live countdown synced to server timestamps</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const mins = Math.max(1, Math.min(1440, Number(timerMins) || 5));
                  setErr(null);
                  try {
                    await api.createTimer({
                      label: timerLabel.trim() || "Timer",
                      duration_seconds: mins * 60,
                    });
                    await load();
                  } catch (e2) {
                    setErr(e2 instanceof Error ? e2.message : "Failed to start timer");
                  }
                }}
                className="flex flex-wrap gap-2"
              >
                <Input
                  aria-label="Timer label"
                  value={timerLabel}
                  onChange={(e) => setTimerLabel(e.target.value)}
                  className="min-w-[130px] flex-1"
                />
                <Input
                  type="number"
                  min={1}
                  max={1440}
                  aria-label="Timer minutes"
                  value={timerMins}
                  onChange={(e) => setTimerMins(e.target.value)}
                  className="w-24"
                />
                <Button type="submit" size="sm">
                  Start (min)
                </Button>
              </form>

              {!data || data.timers.length === 0 ? (
                <p className="text-xs text-muted-foreground">No timers active.</p>
              ) : (
                <div className="space-y-2">
                  {data.timers.map((tm) => (
                    <div
                      key={tm.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-white">{tm.label}</span>
                        <Badge variant={tm.status === "running" ? "success" : "secondary"}>
                          {formatRemaining(tm.ends_at, tm.status, nowMs)}
                        </Badge>
                      </div>
                      <Button
                        size="icon"
                        variant="ghost"
                        aria-label={`Delete timer ${tm.label}`}
                        onClick={async () => {
                          await api.deleteTimer(tm.id);
                          await load();
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
