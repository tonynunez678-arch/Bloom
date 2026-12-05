"use client";

import { useEffect } from "react";
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from "react-leaflet";
import { hasNoReports, type CafeResult } from "@/lib/api";

type Props = {
  center: [number, number];
  centerLabel: string;
  cafes: CafeResult[];
  selectedId: number | null;
  onSelect: (id: number) => void;
};

// Sage for strong matches, coffee for middling, muted for weak or unknown.
function color(c: CafeResult) {
  if (hasNoReports(c)) return "#c9bcae";
  if (c.score >= 75) return "#5f7d5a";
  if (c.score >= 55) return "#6f4e37";
  return "#a8988a";
}

function Follow({ center, selected }: { center: [number, number]; selected: [number, number] | null }) {
  const map = useMap();
  useEffect(() => { map.setView(center, Math.max(map.getZoom(), 14)); }, [map, center]);
  useEffect(() => { if (selected) map.panTo(selected); }, [map, selected]);
  return null;
}

export default function CafeMap({ center, centerLabel, cafes, selectedId, onSelect }: Props) {
  const selected = cafes.find((c) => c.id === selectedId);
  return (
    <MapContainer center={center} zoom={14} style={{ height: "100%", width: "100%" }}>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <Follow center={center} selected={selected ? [selected.lat, selected.lng] : null} />
      <CircleMarker center={center} radius={7}
        pathOptions={{ color: "#2b2118", fillColor: "#e8b4b0", fillOpacity: 1, weight: 2 }}>
        <Tooltip>{centerLabel}</Tooltip>
      </CircleMarker>
      {cafes.map((c) => (
        <CircleMarker
          key={c.id}
          center={[c.lat, c.lng]}
          radius={c.id === selectedId ? 13 : 9}
          pathOptions={{ color: c.id === selectedId ? "#2b2118" : "#fffaf3", weight: 2, fillColor: color(c), fillOpacity: 0.9 }}
          eventHandlers={{ click: () => onSelect(c.id) }}
        >
          <Tooltip>{c.name} · {hasNoReports(c) ? "no reports yet" : Math.round(c.score)}</Tooltip>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
