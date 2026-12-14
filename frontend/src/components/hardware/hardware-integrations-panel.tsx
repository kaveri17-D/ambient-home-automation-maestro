"use client";

import { useCallback, useEffect, useState } from "react";
import { Plug, RefreshCw, Search, ShieldCheck, Trash2, Wifi, WifiOff } from "lucide-react";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

type CatalogResponse = Awaited<ReturnType<typeof api.getHardwareCatalog>>;
type DashboardResponse = Awaited<ReturnType<typeof api.getHardwareDashboard>>;
type CommandRow = Awaited<ReturnType<typeof api.listHardwareCommands>>[number];
type DiscoveredItem = Awaited<ReturnType<typeof api.discoverHardwareDevices>>["devices"][number];

export function HardwareIntegrationsPanel() {
  const { rooms, refreshAll } = useAmbient();
  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [commands, setCommands] = useState<CommandRow[]>([]);
  const [selectedProtocol, setSelectedProtocol] = useState("mqtt");
  const [name, setName] = useState("Home MQTT Broker");
  const [formValues, setFormValues] = useState<Record<string, string | number | boolean>>({});
  const [discovered, setDiscovered] = useState<{ integrationId: number; devices: DiscoveredItem[] } | null>(null);
  const [targetRoomId, setTargetRoomId] = useState<string>("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [cat, dash, cmds] = await Promise.all([
        api.getHardwareCatalog(),
        api.getHardwareDashboard(),
        api.listHardwareCommands(15),
      ]);
      setCatalog(cat);
      setDashboard(dash);
      setCommands(cmds);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load hardware integrations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (!targetRoomId && rooms.length > 0) {
      setTargetRoomId(String(rooms[0].id));
    }
  }, [rooms, targetRoomId]);

  const activeProto = catalog?.protocols.find((p) => p.protocol === selectedProtocol) ?? catalog?.protocols[0];

  const handleProtocolChange = (proto: string) => {
    setSelectedProtocol(proto);
    const meta = catalog?.protocols.find((p) => p.protocol === proto);
    setName(meta ? `${meta.name} Hub` : proto);
    const defaults: Record<string, string | number | boolean> = {};
    meta?.fields.forEach((f) => {
      if (f.default !== undefined) defaults[f.key] = f.default;
    });
    setFormValues(defaults);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const created = await api.createHardwareIntegration({
        name,
        protocol: selectedProtocol,
        config: formValues,
      });
      setStatusMsg(`Saved '${created.name}' (${created.protocol}) with encrypted credentials.`);
      setFormValues({});
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save integration.");
    } finally {
      setBusy(false);
    }
  };

  const handleTest = async (id: number) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.testHardwareIntegration(id);
      setStatusMsg(
        res.health.connected
          ? `Integration #${id} connected (circuit: ${res.health.circuit_state}).`
          : `Integration #${id} unreachable: ${res.health.last_error || "connection failed"}`
      );
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Connectivity test failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleDiscover = async (id: number) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.discoverHardwareDevices(id);
      setDiscovered({ integrationId: id, devices: res.devices });
      setStatusMsg(`Discovered ${res.count} device(s) on integration #${id}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Discovery failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (integrationId: number, dev: DiscoveredItem) => {
    if (!targetRoomId) {
      setErrorMsg("Create or select a room before registering discovered hardware.");
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    try {
      await api.registerDiscoveredDevice(integrationId, {
        room_id: Number(targetRoomId),
        native_device_id: dev.native_device_id,
        name: dev.name,
        device_type: dev.device_type,
        manufacturer: dev.manufacturer,
        model: dev.model,
        firmware_version: dev.firmware_version,
        capabilities: dev.capabilities,
      });
      setStatusMsg(`Registered '${dev.name}' into room #${targetRoomId}.`);
      await Promise.all([loadData(), refreshAll()]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to register device.");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: number) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      await api.deleteHardwareIntegration(id);
      setStatusMsg(`Removed integration #${id}.`);
      if (discovered?.integrationId === id) setDiscovered(null);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to remove integration.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Card>
          <CardContent className="pt-4">
            <p className="text-xs text-muted-foreground">Integrations</p>
            <p className="text-2xl font-semibold">{dashboard?.total_integrations ?? 0}</p>
            <p className="text-xs text-emerald-400">{dashboard?.connected_integrations ?? 0} connected</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <p className="text-xs text-muted-foreground">Connected Devices</p>
            <p className="text-2xl font-semibold">{dashboard?.online_devices ?? 0}</p>
            <p className="text-xs text-muted-foreground">of {dashboard?.total_devices ?? 0} total</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <p className="text-xs text-muted-foreground">Offline Devices</p>
            <p className="text-2xl font-semibold">{dashboard?.offline_devices ?? 0}</p>
            <p className="text-xs text-muted-foreground">monitored via availability</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <p className="text-xs text-muted-foreground">Failed Commands</p>
            <p className="text-2xl font-semibold">{dashboard?.failed_commands_recent ?? 0}</p>
            <p className="text-xs text-muted-foreground">recent audit window</p>
          </CardContent>
        </Card>
      </div>

      {statusMsg && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {errorMsg}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Plug className="h-4 w-4 text-indigo-400" />
            Hardware Onboarding Wizard
          </CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreate} className="space-y-3">
            <div className="grid gap-3 md:grid-cols-2">
              <div className="space-y-1">
                <Label>Protocol / Platform</Label>
                <select
                  value={selectedProtocol}
                  onChange={(e) => handleProtocolChange(e.target.value)}
                  className="h-9 w-full rounded-lg border border-input bg-background/70 px-2.5 text-sm"
                >
                  {(catalog?.protocols ?? []).map((p) => (
                    <option key={p.protocol} value={p.protocol}>
                      {p.name} ({p.category})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <Label>Integration Name</Label>
                <Input value={name} onChange={(e) => setName(e.target.value)} required />
              </div>
            </div>

            {activeProto?.requires_gateway && (
              <p className="rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-200">
                Requires a local Ziva IoT Gateway or coordinator bridge on your LAN (not directly reachable from serverless cloud).
              </p>
            )}

            <div className="grid gap-3 md:grid-cols-2">
              {(activeProto?.fields ?? []).map((f) => (
                <div key={f.key} className="space-y-1">
                  <Label>{f.label}</Label>
                  {f.type === "select" ? (
                    <select
                      value={String(formValues[f.key] ?? f.default ?? "")}
                      onChange={(e) => setFormValues((prev) => ({ ...prev, [f.key]: e.target.value }))}
                      className="h-9 w-full rounded-lg border border-input bg-background/70 px-2.5 text-sm"
                    >
                      {(f.options ?? []).map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  ) : f.type === "boolean" ? (
                    <label className="flex h-9 items-center gap-2 text-xs text-muted-foreground">
                      <input
                        type="checkbox"
                        checked={Boolean(formValues[f.key] ?? f.default ?? false)}
                        onChange={(e) => setFormValues((prev) => ({ ...prev, [f.key]: e.target.checked }))}
                      />
                      Enable {f.label}
                    </label>
                  ) : (
                    <Input
                      type={f.type === "password" ? "password" : f.type === "number" ? "number" : "text"}
                      placeholder={f.placeholder || ""}
                      required={Boolean(f.required)}
                      value={String(formValues[f.key] ?? f.default ?? "")}
                      onChange={(e) =>
                        setFormValues((prev) => ({
                          ...prev,
                          [f.key]: f.type === "number" ? Number(e.target.value) : e.target.value,
                        }))
                      }
                    />
                  )}
                </div>
              ))}
            </div>

            <div className="flex items-center justify-between pt-1">
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                Secrets are Fernet-encrypted on the backend and never stored in browser storage.
              </span>
              <Button type="submit" disabled={busy || loading}>
                Save Integration
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Configured Integrations &amp; Discovery</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {!dashboard?.integrations.length ? (
            <p className="text-xs text-muted-foreground">
              No hardware integrations configured yet. Use the wizard above to connect MQTT, Home Assistant, ESPHome, Matter, Zigbee, Z-Wave, LAN HTTP, or BLE.
            </p>
          ) : (
            dashboard.integrations.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 bg-muted/20 px-3 py-2.5 text-sm"
              >
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    {item.status === "connected" ? (
                      <Wifi className="h-4 w-4 text-emerald-400" />
                    ) : (
                      <WifiOff className="h-4 w-4 text-amber-400" />
                    )}
                    <span className="font-medium">{item.name}</span>
                    <Badge variant="secondary">{item.protocol}</Badge>
                    <Badge variant={item.status === "connected" ? "default" : "secondary"}>{item.status}</Badge>
                  </div>
                  {item.last_error && <p className="text-xs text-rose-300">{item.last_error}</p>}
                </div>
                <div className="flex items-center gap-1.5">
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => handleTest(item.id)}>
                    <RefreshCw className="mr-1 h-3.5 w-3.5" /> Test
                  </Button>
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => handleDiscover(item.id)}>
                    <Search className="mr-1 h-3.5 w-3.5" /> Discover
                  </Button>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => handleDelete(item.id)}>
                    <Trash2 className="h-4 w-4 text-rose-400" />
                  </Button>
                </div>
              </div>
            ))
          )}

          {discovered && (
            <div className="mt-3 space-y-2 rounded-lg border border-indigo-400/25 bg-indigo-950/20 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-indigo-200">
                  Discovered Devices ({discovered.devices.length})
                </span>
                <select
                  value={targetRoomId}
                  onChange={(e) => setTargetRoomId(e.target.value)}
                  className="h-8 rounded-md border border-input bg-background/70 px-2 text-xs"
                >
                  <option value="">Target Room...</option>
                  {rooms.map((r) => (
                    <option key={r.id} value={String(r.id)}>
                      {r.name}
                    </option>
                  ))}
                </select>
              </div>
              {discovered.devices.length === 0 ? (
                <p className="text-xs text-muted-foreground">No devices reported by integration.</p>
              ) : (
                discovered.devices.map((d) => (
                  <div key={d.native_device_id} className="flex items-center justify-between gap-2 rounded bg-background/50 px-2.5 py-2 text-xs">
                    <div>
                      <p className="font-medium">{d.name}</p>
                      <p className="text-muted-foreground">
                        {d.manufacturer} · {d.model} · Caps: {d.capabilities.join(", ")}
                      </p>
                    </div>
                    <Button size="sm" disabled={busy} onClick={() => handleRegister(discovered.integrationId, d)}>
                      Register
                    </Button>
                  </div>
                ))
              )}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent Hardware Command Audit</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1.5 text-xs">
          {commands.length === 0 ? (
            <p className="text-muted-foreground">No hardware commands logged yet.</p>
          ) : (
            commands.map((c) => (
              <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-border/50 px-2.5 py-1.5">
                <div>
                  <span className="font-medium">Device #{c.device_id}</span> · <code>{c.action}</code>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={c.acknowledged ? "default" : "secondary"}>{c.status}</Badge>
                  <span className="text-muted-foreground">{c.duration_ms}ms</span>
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
