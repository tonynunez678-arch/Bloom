"use client";

import { useEffect } from "react";
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { CafeResult } from "@/lib/api";

type Props = {
  center: [number, number];
  cafes: CafeResult[];
  selectedId: number | null;
  onSelect: (id: number) => void;
};

// Sage for strong matches, coffee for middling, muted for weak.
function color(score: number) {
  if (score >= 75) return "#5f7d5a";
  if (score >= 55) return "#6f4e37";
  return "#a8988a";
}

function Recenter({ center }: { center: [number, number] }) {
  const map = useMap();
  useEffect(() => {
    map.setView(center);
  }, [map, center]);
  return null;
}

export default function CafeMap({ center, cafes, selectedId, onSelect }: Props) {
  return (
    <MapContainer center={center} zoom={14} style={{ height: "100%", width: "100%" }}>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <Recenter center={center} />
      <CircleMarker center={center} radius={6}
        pathOptions={{ color: "#2b2118", fillColor: "#e8b4b0", fillOpacity: 1, weight: 2 }}>
        <Tooltip>You are here</Tooltip>
      </CircleMarker>
      {cafes.map((c) => (
        <CircleMarker
          key={c.id}
          center={[c.lat, c.lng]}
          radius={c.id === selectedId ? 13 : 9}
          pathOptions={{
            color: c.id === selectedId ? "#2b2118" : "#fffaf3",
            weight: 2,
            fillColor: color(c.score),
            fillOpacity: 0.9,
          }}
          eventHandlers={{ click: () => onSelect(c.id) }}
        >
          <Tooltip>{c.name} · {Math.round(c.score)}</Tooltip>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
