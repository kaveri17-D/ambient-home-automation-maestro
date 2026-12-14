"use client";

import { HardwareIntegrationsPanel } from "@/components/hardware/hardware-integrations-panel";

export default function IntegrationsPage() {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Hardware Integrations</h1>
        <p className="text-sm text-muted-foreground">
          Connect, discover, onboard, and monitor MQTT, Home Assistant, ESPHome, Matter, Zigbee, Z-Wave, LAN, and BLE hardware.
        </p>
      </div>
      <HardwareIntegrationsPanel />
    </div>
  );
}
