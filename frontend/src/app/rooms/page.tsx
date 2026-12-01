"use client";

import React, { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Minus, Plus, Trash2 } from "lucide-react";
import { z } from "zod";

import { useAmbient } from "@/components/providers/ambient-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";

const roomSchema = z.object({
  name: z.string().min(2, "Room name required"),
  floor: z.string().min(1, "Floor required"),
  room_type: z.string().min(1),
  target_temperature: z.coerce.number().min(14).max(32),
});

type RoomForm = z.infer<typeof roomSchema>;

export default function RoomsPage() {
  const { rooms, devices, sensors, refreshAll } = useAmbient();
  const [err, setErr] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<RoomForm>({
    resolver: zodResolver(roomSchema),
    defaultValues: { name: "", floor: "Ground", room_type: "living", target_temperature: 22.5 },
  });

  const onCreate = async (values: RoomForm) => {
    setErr(null);
    try {
      await api.createRoom(values);
      reset();
      await refreshAll();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to create room");
    }
  };

  const adjustTemp = async (roomId: number, nextTemp: number) => {
    await api.updateRoom(roomId, { target_temperature: Math.max(15, Math.min(32, nextTemp)) });
    await refreshAll();
  };

  const toggleOccupied = async (roomId: number, current: boolean) => {
    await api.updateRoom(roomId, { is_occupied: !current });
    await refreshAll();
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Add Smart Room</CardTitle>
          <CardDescription>Organize devices and environmental sensors by zone</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onCreate)} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div className="space-y-1">
              <Label>Name</Label>
              <Input placeholder="Guest Suite" {...register("name")} />
              {errors.name && <p className="text-xs text-rose-400">{errors.name.message}</p>}
            </div>
            <div className="space-y-1">
              <Label>Floor</Label>
              <Input placeholder="First" {...register("floor")} />
            </div>
            <div className="space-y-1">
              <Label>Type</Label>
              <select
                {...register("room_type")}
                className="flex h-10 w-full rounded-lg border border-input bg-background/70 px-3 text-sm"
              >
                <option value="living">Living</option>
                <option value="bedroom">Bedroom</option>
                <option value="kitchen">Kitchen</option>
                <option value="office">Office</option>
                <option value="hallway">Hallway</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label>Target Temp (°C)</Label>
              <Input type="number" step="0.5" {...register("target_temperature")} />
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={isSubmitting}>
                {isSubmitting ? "Creating..." : "Add Room"}
              </Button>
            </div>
          </form>
          {err && <p className="mt-2 text-xs text-rose-400">{err}</p>}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {rooms.map((room) => {
          const roomDevices = devices.filter((d) => d.room_id === room.id);
          const roomSensors = sensors.filter((s) => s.room_id === room.id);
          return (
            <Card key={room.id}>
              <CardHeader className="flex flex-row items-start justify-between">
                <div>
                  <CardTitle>{room.name}</CardTitle>
                  <CardDescription>
                    {room.floor} Floor · {room.room_type}
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2">
                  <button onClick={() => void toggleOccupied(room.id, room.is_occupied)}>
                    <Badge variant={room.is_occupied ? "success" : "secondary"}>
                      {room.is_occupied ? "Occupied" : "Vacant"}
                    </Badge>
                  </button>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={async () => {
                      await api.deleteRoom(room.id);
                      await refreshAll();
                    }}
                    aria-label={`Delete ${room.name}`}
                  >
                    <Trash2 className="h-4 w-4 text-muted-foreground" />
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center justify-between rounded-lg border border-border/70 bg-background/50 p-3">
                  <span className="text-xs text-muted-foreground">Target Temperature</span>
                  <div className="flex items-center gap-2">
                    <Button
                      size="icon"
                      variant="outline"
                      onClick={() => void adjustTemp(room.id, room.target_temperature - 0.5)}
                    >
                      <Minus className="h-3 w-3" />
                    </Button>
                    <span className="w-14 text-center text-sm font-semibold">
                      {room.target_temperature.toFixed(1)}°C
                    </span>
                    <Button
                      size="icon"
                      variant="outline"
                      onClick={() => void adjustTemp(room.id, room.target_temperature + 0.5)}
                    >
                      <Plus className="h-3 w-3" />
                    </Button>
                  </div>
                </div>

                <div className="flex justify-between text-xs text-muted-foreground">
                  <span>{roomDevices.length} device(s)</span>
                  <span>{roomSensors.length} sensor(s)</span>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
