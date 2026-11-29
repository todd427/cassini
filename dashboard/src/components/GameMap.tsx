import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl, { type GeoJSONSource, type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { STATUS_META } from "../types/contract";
import type { TacticalSnapshotResponse } from "../types/game";
import { StormFxCanvas } from "./StormFxCanvas";

const OSM_BRIGHTNESS_KEY = "eip_osm_brightness_v1";
const OSM_ENABLED_KEY = "eip_osm_enabled_v1";

function loadOsmEnabled(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const raw = window.localStorage.getItem(OSM_ENABLED_KEY);
    if (raw === "0") return false;
    if (raw === "1") return true;
  } catch {
    // ignore storage errors
  }
  return true;
}

function loadOsmBrightness(): number {
  if (typeof window === "undefined") return 75;
  try {
    const raw = Number(window.localStorage.getItem(OSM_BRIGHTNESS_KEY));
    if (Number.isFinite(raw) && raw >= 20 && raw <= 100) return raw;
  } catch {
    // ignore storage errors
  }
  return 75;
}

function computeOsmPaint(brightnessPct: number, theme: "dark" | "light") {
  const t = Math.max(0, Math.min(1, (brightnessPct - 20) / 80));
  if (theme === "light") {
    return {
      opacity: Number((0.35 + 0.65 * t).toFixed(2)),
      saturation: Number((-0.4 + 0.4 * t).toFixed(2)),
      brightnessMax: 1.0,
      contrast: 0.05,
    };
  }
  return {
    opacity: Number((0.28 + 0.69 * t).toFixed(2)),
    saturation: Number((-0.68 + 0.63 * t).toFixed(2)),
    brightnessMax: Number((0.42 + 0.58 * t).toFixed(2)),
    contrast: 0.08,
  };
}

interface MapToast {
  id: number;
  tone: "info" | "warning" | "hazard" | "verified";
  text: string;
}

interface GameMapProps {
  snapshot: TacticalSnapshotResponse;
  busy: boolean;
  droneScanEdgeId: string | null;
  mapToast: MapToast | null;
  theme?: "dark" | "light";
  isMapFocused?: boolean;
  resetViewSignal?: number;
  onToggleMapFocus?: () => void;
  onDriveEdge: (edgeId: string) => void;
  onFocusEdge: (edgeId: string) => void;
  onSelectUnit: (unitId: string) => void;
}

interface HoverTelemetry {
  x: number;
  y: number;
  title: string;
  badge: string;
  tone: "neutral" | "conflict" | "hazard" | "water";
  lines: string[];
  hint?: string;
}

interface LabelEntry {
  el: HTMLDivElement;
  lngLat: [number, number];
  priority: number;
  anchor: "bottom" | "center";
}

type BoundsTuple = [[number, number], [number, number]];

function buildGameGraticule(): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = [];
  for (let lon = -9.8; lon <= -5.2; lon += 0.04) {
    features.push({
      type: "Feature",
      properties: {},
      geometry: {
        type: "LineString",
        coordinates: [
          [Number(lon.toFixed(3)), 52.0],
          [Number(lon.toFixed(3)), 54.6],
        ],
      },
    });
  }
  for (let lat = 52.0; lat <= 54.6; lat += 0.04) {
    features.push({
      type: "Feature",
      properties: {},
      geometry: {
        type: "LineString",
        coordinates: [
          [-9.8, Number(lat.toFixed(3))],
          [-5.2, Number(lat.toFixed(3))],
        ],
      },
    });
  }
  return { type: "FeatureCollection", features };
}

function buildTacticalStyle(
  enableOsmTiles: boolean,
  theme: "dark" | "light",
  osmBrightness: number,
): StyleSpecification {
  const isLight = theme === "light";
  const osmPaint = computeOsmPaint(osmBrightness, theme);
  const sources: StyleSpecification["sources"] = {
    graticule: { type: "geojson", data: buildGameGraticule() },
    coverage: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    flood: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    "edges-all": { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    "edges-traversed": { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    "edges-reachable": { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    "edges-focused": { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    nodes: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
    "intel-points": { type: "geojson", data: { type: "FeatureCollection", features: [] } },
  };

  const layers: StyleSpecification["layers"] = [
    {
      id: "canvas-bg",
      type: "background",
      paint: { "background-color": isLight ? "#eef2f6" : "#0b0e13" },
    },
  ];

  if (enableOsmTiles) {
    sources["osm-raster"] = {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      attribution: "© OpenStreetMap contributors",
    };
    layers.push({
      id: "osm-basemap",
      type: "raster",
      source: "osm-raster",
      paint: {
        "raster-opacity": osmPaint.opacity,
        "raster-saturation": osmPaint.saturation,
        "raster-brightness-max": osmPaint.brightnessMax,
        "raster-contrast": osmPaint.contrast,
      },
    });
  }

  layers.push(
    {
      id: "graticule-lines",
      type: "line",
      source: "graticule",
      paint: {
        "line-color": isLight ? "#d4dde8" : "#1c2230",
        "line-width": 1,
        "line-opacity": enableOsmTiles ? 0.22 : 0.72,
      },
    },
    {
      id: "coverage-fill",
      type: "fill",
      source: "coverage",
      paint: {
        "fill-color": "#64748b",
        "fill-opacity": isLight ? 0.08 : 0.09,
      },
    },
    {
      id: "coverage-outline",
      type: "line",
      source: "coverage",
      paint: {
        "line-color": isLight ? "#64748b" : "#94a3b8",
        "line-width": 1.6,
        "line-dasharray": [4, 3],
      },
    },
    {
      id: "flood-fill",
      type: "fill",
      source: "flood",
      paint: {
        "fill-color": [
          "match",
          ["get", "tone"],
          "debrief",
          "#f43f5e",
          "stale",
          "#64748b",
          "#0284c7",
        ],
        "fill-opacity": [
          "match",
          ["get", "tone"],
          "debrief",
          isLight ? 0.26 : 0.32,
          "stale",
          0.18,
          isLight ? 0.36 : 0.44,
        ],
      },
    },
    {
      id: "flood-outline",
      type: "line",
      source: "flood",
      paint: {
        "line-color": [
          "match",
          ["get", "tone"],
          "debrief",
          "#e11d48",
          "stale",
          "#94a3b8",
          isLight ? "#0369a1" : "#38bdf8",
        ],
        "line-width": 2.2,
      },
    },
    {
      id: "edges-casing-line",
      type: "line",
      source: "edges-all",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": isLight ? "#ffffff" : "#05070a",
        "line-width": 7.5,
        "line-opacity": 0.92,
      },
    },
    {
      id: "edges-all-line",
      type: "line",
      source: "edges-all",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": [
          "case",
          ["==", ["get", "discovered_hazard"], "shallow_flood"],
          "#f59e0b",
          ["==", ["get", "discovered_hazard"], "flooded"],
          "#f43f5e",
          ["==", ["get", "discovered_hazard"], "washed_out"],
          "#f43f5e",
          ["==", ["get", "discovered_hazard"], "closed_bridge"],
          "#f43f5e",
          ["==", ["get", "eip_status"], "potential_conflict"],
          "#f59e0b",
          ["==", ["get", "eip_status"], "no_mapped_overlap"],
          isLight ? "#334155" : "#cbd5e1",
          isLight ? "#94a3b8" : "#525e73",
        ],
        "line-width": 3.4,
        "line-opacity": 0.88,
        "line-dasharray": [2, 1.5],
      },
    },
    {
      id: "edges-reachable-casing",
      type: "line",
      source: "edges-reachable",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": isLight ? "#475569" : "#e2e8f0",
        "line-width": 10,
        "line-opacity": isLight ? 0.2 : 0.24,
      },
    },
    {
      id: "edges-reachable-line",
      type: "line",
      source: "edges-reachable",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": [
          "case",
          ["==", ["get", "discovered_hazard"], "shallow_flood"],
          "#f59e0b",
          ["==", ["get", "discovered_hazard"], "flooded"],
          "#f43f5e",
          ["==", ["get", "discovered_hazard"], "washed_out"],
          "#f43f5e",
          ["==", ["get", "discovered_hazard"], "closed_bridge"],
          "#f43f5e",
          ["==", ["get", "eip_status"], "potential_conflict"],
          "#f59e0b",
          ["==", ["get", "eip_status"], "no_mapped_overlap"],
          isLight ? "#0f172a" : "#f1f5f9",
          isLight ? "#64748b" : "#94a3b8",
        ],
        "line-width": 5,
      },
    },
    {
      id: "edges-traversed-line",
      type: "line",
      source: "edges-traversed",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": isLight ? "#1e293b" : "#f8fafc",
        "line-width": 4.2,
        "line-opacity": 0.95,
      },
    },
    {
      id: "edges-focused-line",
      type: "line",
      source: "edges-focused",
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": isLight ? "#4f46e5" : "#818cf8",
        "line-width": 2.4,
        "line-opacity": 0.95,
      },
    },
    {
      id: "intel-points-layer",
      type: "circle",
      source: "intel-points",
      paint: {
        "circle-radius": 6.5,
        "circle-color": [
          "match",
          ["get", "category"],
          "official_notice",
          "#f43f5e",
          "social_media",
          "#f59e0b",
          "eyewitness_report",
          "#f59e0b",
          isLight ? "#4f46e5" : "#818cf8",
        ],
        "circle-stroke-color": isLight ? "#ffffff" : "#0b0e13",
        "circle-stroke-width": 2,
      },
    },
    {
      id: "nodes-layer",
      type: "circle",
      source: "nodes",
      paint: {
        "circle-radius": [
          "case",
          ["==", ["get", "is_current"], true],
          10,
          ["==", ["get", "is_sos_active"], true],
          10,
          ["==", ["get", "is_reachable_target"], true],
          8.5,
          ["==", ["get", "role"], "destination"],
          9.5,
          6,
        ],
        "circle-color": [
          "case",
          ["==", ["get", "is_current"], true],
          isLight ? "#0f172a" : "#f8fafc",
          ["==", ["get", "is_sos_active"], true],
          "#f43f5e",
          ["==", ["get", "role"], "destination"],
          "#f59e0b",
          ["==", ["get", "is_reachable_target"], true],
          isLight ? "#334155" : "#e2e8f0",
          ["==", ["get", "visited"], true],
          isLight ? "#64748b" : "#94a3b8",
          isLight ? "#cbd5e1" : "#3a4559",
        ],
        "circle-stroke-color": isLight ? "#ffffff" : "#0b0e13",
        "circle-stroke-width": 2.5,
      },
    },
  );

  return { version: 8, sources, layers };
}

function computeNetworkBounds(snapshot: TacticalSnapshotResponse): BoundsTuple {
  let minLon = Infinity;
  let minLat = Infinity;
  let maxLon = -Infinity;
  let maxLat = -Infinity;

  for (const n of snapshot.nodes) {
    minLon = Math.min(minLon, n.coordinates[0]);
    maxLon = Math.max(maxLon, n.coordinates[0]);
    minLat = Math.min(minLat, n.coordinates[1]);
    maxLat = Math.max(maxLat, n.coordinates[1]);
  }
  return [
    [minLon - 0.015, minLat - 0.012],
    [maxLon + 0.015, maxLat + 0.012],
  ];
}

function interpolateAlongLine(coords: [number, number][], t: number): [number, number] {
  if (coords.length === 0) return [0, 0];
  if (coords.length === 1 || t <= 0) return coords[0];
  if (t >= 1) return coords[coords.length - 1];

  const totalSegs = coords.length - 1;
  const scaled = t * totalSegs;
  const idx = Math.min(totalSegs - 1, Math.floor(scaled));
  const localT = scaled - idx;
  const a = coords[idx];
  const b = coords[idx + 1];
  return [a[0] + (b[0] - a[0]) * localT, a[1] + (b[1] - a[1]) * localT];
}

export function GameMap({
  snapshot,
  busy,
  droneScanEdgeId,
  mapToast,
  theme = "dark",
  isMapFocused = false,
  resetViewSignal = 0,
  onToggleMapFocus,
  onDriveEdge,
  onFocusEdge,
  onSelectUnit,
}: GameMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const labelMarkersRef = useRef<maplibregl.Marker[]>([]);
  const labelEntriesRef = useRef<LabelEntry[]>([]);
  const declutterRafRef = useRef<number | null>(null);
  const unitMarkersRef = useRef<Map<string, maplibregl.Marker>>(new Map());
  const droneMarkerRef = useRef<maplibregl.Marker | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const droneAnimRef = useRef<number | null>(null);

  const onDriveRef = useRef(onDriveEdge);
  const onFocusRef = useRef(onFocusEdge);
  const onSelectUnitRef = useRef(onSelectUnit);
  const snapshotRef = useRef(snapshot);
  const busyRef = useRef(busy);
  onDriveRef.current = onDriveEdge;
  onFocusRef.current = onFocusEdge;
  onSelectUnitRef.current = onSelectUnit;
  snapshotRef.current = snapshot;
  busyRef.current = busy;

  const [mapReady, setMapReady] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const [enableOsmTiles, setEnableOsmTiles] = useState<boolean>(() => loadOsmEnabled());
  const [osmBrightness, setOsmBrightness] = useState<number>(() => loadOsmBrightness());
  const [enableWeatherFx, setEnableWeatherFx] = useState(true);
  const [shaking, setShaking] = useState(false);
  const [hoverTelemetry, setHoverTelemetry] = useState<HoverTelemetry | null>(null);

  const handleOsmEnabledChange = (checked: boolean) => {
    setEnableOsmTiles(checked);
    try {
      window.localStorage.setItem(OSM_ENABLED_KEY, checked ? "1" : "0");
    } catch {
      // ignore storage errors
    }
  };

  const handleOsmBrightnessChange = (val: number) => {
    setOsmBrightness(val);
    try {
      window.localStorage.setItem(OSM_BRIGHTNESS_KEY, String(val));
    } catch {
      // ignore storage errors
    }
  };

  const bounds = useMemo(() => computeNetworkBounds(snapshot), [snapshot.mission_id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Offline deterministic screen-space bounding-box collision declutterer for HTML labels
  const runLabelDeclutter = () => {
    const map = mapRef.current;
    if (!map) return;
    const entries = [...labelEntriesRef.current].sort((a, b) => b.priority - a.priority);
    const placed: Array<{ x1: number; y1: number; x2: number; y2: number }> = [];
    const padX = 5;
    const padY = 4;

    for (const item of entries) {
      const pt = map.project(item.lngLat);
      const w = Math.max(item.el.offsetWidth || 72, 40);
      const h = Math.max(item.el.offsetHeight || 20, 18);
      const x1 = pt.x - w / 2 - padX;
      const x2 = pt.x + w / 2 + padX;
      const y1 = item.anchor === "bottom" ? pt.y - 11 - h - padY : pt.y - h / 2 - padY;
      const y2 = item.anchor === "bottom" ? pt.y - 11 + padY : pt.y + h / 2 + padY;

      let collides = false;
      for (const box of placed) {
        if (x1 < box.x2 && x2 > box.x1 && y1 < box.y2 && y2 > box.y1) {
          collides = true;
          break;
        }
      }

      if (collides) {
        item.el.style.visibility = "hidden";
        item.el.style.opacity = "0";
      } else {
        item.el.style.visibility = "visible";
        item.el.style.opacity = "1";
        placed.push({ x1, y1, x2, y2 });
      }
    }
  };

  const scheduleDeclutter = () => {
    if (declutterRafRef.current !== null) cancelAnimationFrame(declutterRafRef.current);
    declutterRafRef.current = requestAnimationFrame(() => {
      declutterRafRef.current = null;
      runLabelDeclutter();
    });
  };

  useEffect(() => {
    if (!containerRef.current) return;
    setMapReady(false);
    setMapError(null);

    let map: maplibregl.Map;
    try {
      map = new maplibregl.Map({
        container: containerRef.current,
        style: buildTacticalStyle(enableOsmTiles, theme, osmBrightness),
        center: [
          (bounds[0][0] + bounds[1][0]) / 2,
          (bounds[0][1] + bounds[1][1]) / 2,
        ],
        zoom: 12,
        attributionControl: false,
      });
    } catch (err) {
      setMapError(err instanceof Error ? err.message : "Unable to initialise MapLibre canvas.");
      return;
    }

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    map.on("load", () => {
      mapRef.current = map;
      setMapReady(true);
      map.fitBounds(bounds, { padding: 48, duration: 0, maxZoom: 13.5 });
      scheduleDeclutter();
    });

    map.on("move", scheduleDeclutter);
    map.on("zoom", scheduleDeclutter);
    map.on("resize", scheduleDeclutter);

    // Automatically resize MapLibre canvas when side panels collapse/expand
    const resizeObserver =
      typeof ResizeObserver !== "undefined" && containerRef.current
        ? new ResizeObserver(() => {
            map.resize();
            scheduleDeclutter();
          })
        : null;
    if (resizeObserver && containerRef.current) {
      resizeObserver.observe(containerRef.current);
    }

    map.on("click", "edges-reachable-line", (e) => {
      if (busyRef.current) return;
      const edgeId = e.features?.[0]?.properties?.edge_id;
      if (typeof edgeId === "string") {
        onDriveRef.current(edgeId);
      }
    });

    map.on("click", "edges-all-line", (e) => {
      const edgeId = e.features?.[0]?.properties?.edge_id;
      if (typeof edgeId === "string") {
        onFocusRef.current(edgeId);
      }
    });

    map.on("click", "nodes-layer", (e) => {
      if (busyRef.current) return;
      const nodeId = e.features?.[0]?.properties?.node_id;
      if (typeof nodeId !== "string") return;
      const snap = snapshotRef.current;
      const connecting = snap.edges.find(
        (ed) =>
          snap.reachable_edge_ids.includes(ed.id) &&
          ((ed.from_node === snap.state.current_node_id && ed.to_node === nodeId) ||
            (ed.to_node === snap.state.current_node_id && ed.from_node === nodeId)),
      );
      if (connecting) {
        onDriveRef.current(connecting.id);
      }
    });

    for (const layerId of ["edges-reachable-line", "nodes-layer", "edges-all-line"]) {
      map.on("mouseenter", layerId, () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", layerId, () => {
        map.getCanvas().style.cursor = "";
      });
    }

    // Interactive map hover telemetry card (lets players navigate in Expand Map mode)
    const handleHoverMove = (e: maplibregl.MapMouseEvent) => {
      const snap = snapshotRef.current;
      const queryLayers = [
        "nodes-layer",
        "edges-reachable-line",
        "edges-all-line",
        "flood-fill",
      ].filter((id) => Boolean(map.getLayer(id)));
      const hits = map.queryRenderedFeatures(e.point, { layers: queryLayers });
      if (!hits.length) {
        setHoverTelemetry(null);
        return;
      }

      const top = hits[0];
      const layerId = top.layer.id;
      const props = top.properties ?? {};
      const stageW = containerRef.current?.clientWidth ?? 640;
      const stageH = containerRef.current?.clientHeight ?? 500;
      const clampedX = Math.max(14, Math.min(stageW - 258, e.point.x + 14));
      const clampedY = Math.max(14, Math.min(stageH - 135, e.point.y + 14));

      if (layerId === "nodes-layer" && typeof props.node_id === "string") {
        const node = snap.nodes.find((n) => n.id === props.node_id);
        if (!node) return;
        const sos = snap.distress_calls.find(
          (c) => c.target_node_id === node.id && c.status === "active",
        );
        const evac = snap.evac_groups.find(
          (g) => g.node_id === node.id && g.remaining_count > 0,
        );
        const shelter = snap.shelters.find((s) => s.node_id === node.id);
        const isReachable = snap.edges.some(
          (ed) =>
            snap.reachable_edge_ids.includes(ed.id) &&
            ((ed.from_node === snap.state.current_node_id && ed.to_node === node.id) ||
              (ed.to_node === snap.state.current_node_id && ed.from_node === node.id)),
        );
        const lines: string[] = [];
        if (sos) lines.push(`${sos.code}: ${sos.title} (Due T+${sos.deadline_min}m)`);
        if (evac)
          lines.push(
            `${evac.remaining_count} waiting · ${evac.requires_accessible ? "Requires Accessible Mini-Bus" : "Any passenger vehicle"}`,
          );
        if (shelter) lines.push(`Shelter capacity: ${shelter.occupied} / ${shelter.capacity}`);
        if (lines.length === 0) lines.push(`Junction · Role: ${node.role}`);
        setHoverTelemetry({
          x: clampedX,
          y: clampedY,
          title: node.label,
          badge: sos ? "ACTIVE SOS" : evac ? "EVAC GROUP" : shelter ? "SHELTER" : "JUNCTION",
          tone: sos || evac ? "hazard" : shelter ? "water" : "neutral",
          lines,
          hint: isReachable ? "Click junction to drive here" : undefined,
        });
        return;
      }

      if (
        (layerId === "edges-reachable-line" || layerId === "edges-all-line") &&
        typeof props.edge_id === "string"
      ) {
        const edge = snap.edges.find((ed) => ed.id === props.edge_id);
        if (!edge) return;
        const reachable = snap.reachable_edge_ids.includes(edge.id);
        const meta =
          STATUS_META[edge.eip_status as keyof typeof STATUS_META] ??
          STATUS_META.insufficient_evidence;
        const isShallow = edge.discovered_hazard === "shallow_flood";
        const isHaz = Boolean(edge.discovered_hazard && edge.discovered_hazard !== "clear");
        const lines = [
          `${edge.distance_km} km · +${edge.travel_time_min} min · -${edge.fuel_cost} fuel`,
          `EIP: ${meta.label}`,
        ];
        if (isShallow) lines.push("Shallow floodwater — 4×4 Rescue Truck fordable");
        else if (isHaz)
          lines.push(`Confirmed hazard: ${edge.discovered_hazard?.replace("_", " ").toUpperCase()}`);
        else if (edge.drone_verified) lines.push("✦ Scout Drone recon: no visible flooding");

        setHoverTelemetry({
          x: clampedX,
          y: clampedY,
          title: edge.label,
          badge: isHaz ? (isShallow ? "SHALLOW FLOOD" : "HAZARD") : meta.label.toUpperCase(),
          tone: isHaz
            ? isShallow
              ? "conflict"
              : "hazard"
            : meta.tone === "conflict"
              ? "conflict"
              : "neutral",
          lines,
          hint: reachable ? "Click road to drive" : "Click road to inspect EIP audit",
        });
        return;
      }

      if (layerId === "flood-fill" && typeof props.id === "string") {
        const dispatch = snap.dispatches.find((d) => d.id === props.id);
        const toneProp = String(props.tone ?? "fresh");
        setHoverTelemetry({
          x: clampedX,
          y: clampedY,
          title: dispatch ? dispatch.title : "Mapped Flood Extent",
          badge:
            toneProp === "debrief"
              ? "DEBRIEF GROUND TRUTH"
              : toneProp === "stale"
                ? "STALE (>24h)"
                : "FLOOD EXTENT",
          tone: toneProp === "debrief" ? "hazard" : toneProp === "stale" ? "conflict" : "water",
          lines: dispatch
            ? [
                `Source: ${dispatch.raw_publisher ?? dispatch.sender}`,
                `Observed UTC: ${dispatch.raw_observed_at ?? dispatch.reported_timestamp ?? "Unknown"}`,
              ]
            : ["Accepted SAR flood polygon overlay"],
        });
      }
    };

    map.on("mousemove", handleHoverMove);
    map.getCanvas().addEventListener("mouseleave", () => setHoverTelemetry(null));

    return () => {
      resizeObserver?.disconnect();
      if (animFrameRef.current !== null) cancelAnimationFrame(animFrameRef.current);
      if (droneAnimRef.current !== null) cancelAnimationFrame(droneAnimRef.current);
      if (declutterRafRef.current !== null) cancelAnimationFrame(declutterRafRef.current);
      for (const mk of labelMarkersRef.current) mk.remove();
      labelMarkersRef.current = [];
      labelEntriesRef.current = [];
      for (const mk of unitMarkersRef.current.values()) mk.remove();
      unitMarkersRef.current.clear();
      droneMarkerRef.current?.remove();
      droneMarkerRef.current = null;
      map.remove();
      mapRef.current = null;
    };
  }, [enableOsmTiles, theme]); // eslint-disable-line react-hooks/exhaustive-deps

  // Live-update OSM basemap brightness/saturation without rebuilding the MapLibre instance
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !enableOsmTiles || !map.getLayer("osm-basemap")) return;
    const osmPaint = computeOsmPaint(osmBrightness, theme);
    map.setPaintProperty("osm-basemap", "raster-opacity", osmPaint.opacity);
    map.setPaintProperty("osm-basemap", "raster-saturation", osmPaint.saturation);
    map.setPaintProperty("osm-basemap", "raster-brightness-max", osmPaint.brightnessMax);
    map.setPaintProperty("osm-basemap", "raster-contrast", osmPaint.contrast);
  }, [osmBrightness, enableOsmTiles, theme, mapReady]);

  // Micro-shake the tactical map stage when a vehicle hits a hazard
  useEffect(() => {
    if (!snapshot.last_move?.hit_hazard) return;
    setShaking(true);
    const t = window.setTimeout(() => setShaking(false), 520);
    return () => window.clearTimeout(t);
  }, [snapshot.last_move, snapshot.state.hazard_hits]);

  // Animated Scout Drone flyover sweep across scanned corridor
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !droneScanEdgeId) return;
    const edge = snapshot.edges.find((e) => e.id === droneScanEdgeId);
    if (!edge || edge.geometry.coordinates.length < 2) return;

    if (droneAnimRef.current !== null) {
      cancelAnimationFrame(droneAnimRef.current);
    }
    droneMarkerRef.current?.remove();

    const el = document.createElement("div");
    el.className = "drone-sweep-marker";
    el.innerHTML = `<span class="drone-radar-ring"></span><span class="drone-glyph">✦</span>`;
    const coords = edge.geometry.coordinates as [number, number][];
    const marker = new maplibregl.Marker({ element: el, anchor: "center" })
      .setLngLat(coords[0])
      .addTo(map);
    droneMarkerRef.current = marker;

    const startTs = performance.now();
    const durationMs = 700;
    const step = (now: number) => {
      const t = Math.min(1, (now - startTs) / durationMs);
      marker.setLngLat(interpolateAlongLine(coords, t));
      if (t < 1) {
        droneAnimRef.current = requestAnimationFrame(step);
      } else {
        window.setTimeout(() => {
          marker.remove();
          if (droneMarkerRef.current === marker) droneMarkerRef.current = null;
        }, 260);
        droneAnimRef.current = null;
      }
    };
    droneAnimRef.current = requestAnimationFrame(step);
  }, [droneScanEdgeId, mapReady]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    map.fitBounds(bounds, { padding: 48, duration: 350, maxZoom: 13.5 });
  }, [snapshot.mission_id, bounds, mapReady, resetViewSignal]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const coverageFeatures: GeoJSON.Feature[] = [];
    const floodFeatures: GeoJSON.Feature[] = [];
    const intelPointFeatures: GeoJSON.Feature[] = [];

    for (const d of snapshot.dispatches) {
      const ev = d.evidence_record;
      if (ev?.coverage) {
        coverageFeatures.push({
          type: "Feature",
          properties: { id: d.id },
          geometry: ev.coverage as GeoJSON.Geometry,
        });
      }
      if (
        ev?.geometry &&
        (ev.geometry.type === "Polygon" || ev.geometry.type === "MultiPolygon")
      ) {
        const isStale = d.raw_observed_at
          ? Math.abs(Date.parse(snapshot.mission_time_utc) - Date.parse(d.raw_observed_at)) /
              36e5 >
            24
          : false;
        floodFeatures.push({
          type: "Feature",
          properties: { id: d.id, tone: isStale ? "stale" : "fresh" },
          geometry: ev.geometry as GeoJSON.Geometry,
        });
      }
      if (ev?.geometry && ev.geometry.type === "Point") {
        intelPointFeatures.push({
          type: "Feature",
          properties: { id: d.id, title: d.title, category: d.category },
          geometry: ev.geometry as GeoJSON.Geometry,
        });
      }
      if (d.overlay_geometry && d.overlay_geometry.type === "Point") {
        intelPointFeatures.push({
          type: "Feature",
          properties: { id: d.id, title: d.title, category: d.category },
          geometry: d.overlay_geometry as GeoJSON.Geometry,
        });
      }
    }

    if (snapshot.debrief?.true_flood_geometry && floodFeatures.length === 0) {
      floodFeatures.push({
        type: "Feature",
        properties: { id: "debrief-true-flood", tone: "debrief" },
        geometry: snapshot.debrief.true_flood_geometry as GeoJSON.Geometry,
      });
    }

    const reachableSet = new Set(snapshot.reachable_edge_ids);
    const traversedSet = new Set(snapshot.state.traversed_edge_ids);
    const visitedSet = new Set(snapshot.state.visited_node_ids);

    const activeSosByNode = new Map(
      snapshot.distress_calls
        .filter((c) => c.status === "active")
        .map((c) => [c.target_node_id, c]),
    );

    const allEdgeFeatures: GeoJSON.Feature[] = snapshot.edges.map((ed) => ({
      type: "Feature",
      properties: {
        edge_id: ed.id,
        eip_status: ed.eip_status,
        discovered_hazard: ed.discovered_hazard ?? "",
      },
      geometry: ed.geometry as GeoJSON.Geometry,
    }));

    const reachableFeatures = allEdgeFeatures.filter((f) =>
      reachableSet.has(String(f.properties?.edge_id)),
    );
    const traversedFeatures = allEdgeFeatures.filter((f) =>
      traversedSet.has(String(f.properties?.edge_id)),
    );
    const focusedFeatures = allEdgeFeatures.filter(
      (f) => String(f.properties?.edge_id) === snapshot.focused_edge_id,
    );

    const reachableTargets = new Set<string>();
    for (const ed of snapshot.edges) {
      if (!reachableSet.has(ed.id)) continue;
      if (ed.from_node === snapshot.state.current_node_id) reachableTargets.add(ed.to_node);
      if (ed.to_node === snapshot.state.current_node_id) reachableTargets.add(ed.from_node);
    }

    const nodeFeatures: GeoJSON.Feature[] = snapshot.nodes.map((n) => ({
      type: "Feature",
      properties: {
        node_id: n.id,
        label: n.label,
        role: n.role,
        is_current: n.id === snapshot.state.current_node_id,
        is_sos_active: activeSosByNode.has(n.id),
        is_reachable_target: reachableTargets.has(n.id),
        visited: visitedSet.has(n.id),
      },
      geometry: { type: "Point", coordinates: n.coordinates },
    }));

    (map.getSource("coverage") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: coverageFeatures,
    });
    (map.getSource("flood") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: floodFeatures,
    });
    (map.getSource("edges-all") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: allEdgeFeatures,
    });
    (map.getSource("edges-reachable") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: reachableFeatures,
    });
    (map.getSource("edges-traversed") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: traversedFeatures,
    });
    (map.getSource("edges-focused") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: focusedFeatures,
    });
    (map.getSource("nodes") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: nodeFeatures,
    });
    (map.getSource("intel-points") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: intelPointFeatures,
    });

    // Junction, SOS Beacon & Hazard Labels (with priority-based screen-space de-collision)
    for (const mk of labelMarkersRef.current) mk.remove();
    labelMarkersRef.current = [];
    labelEntriesRef.current = [];

    const isCoordinator = snapshot.distress_calls.length > 0;
    const isEvacuation = snapshot.evac_groups.length > 0;
    const evacByNode = new Map(
      snapshot.evac_groups.filter((g) => g.remaining_count > 0).map((g) => [g.node_id, g]),
    );
    const shelterByNode = new Map(snapshot.shelters.map((s) => [s.node_id, s]));

    for (const n of snapshot.nodes) {
      const el = document.createElement("div");
      const sos = activeSosByNode.get(n.id);
      const evac = evacByNode.get(n.id);
      const shelter = shelterByNode.get(n.id);
      const isSingleTarget = !isCoordinator && !isEvacuation && n.id === snapshot.destination_node_id;
      const isReachable = reachableTargets.has(n.id);
      const isCurrent = n.id === snapshot.state.current_node_id;
      let priority = 1;

      if (sos) {
        priority = 4;
        el.className = "map-landmark-label landmark-sos";
        el.textContent = `${sos.code}: ${n.label}`;

        const pulseEl = document.createElement("div");
        pulseEl.className = "sos-pulse-ring";
        const pulseMarker = new maplibregl.Marker({ element: pulseEl, anchor: "center" })
          .setLngLat(n.coordinates)
          .addTo(map);
        labelMarkersRef.current.push(pulseMarker);
      } else if (evac) {
        priority = 4;
        el.className = "map-landmark-label landmark-sos";
        el.textContent = `${evac.requires_accessible ? "♿" : "👥"} ${evac.remaining_count} waiting · ${n.label}`;

        const pulseEl = document.createElement("div");
        pulseEl.className = "sos-pulse-ring";
        const pulseMarker = new maplibregl.Marker({ element: pulseEl, anchor: "center" })
          .setLngLat(n.coordinates)
          .addTo(map);
        labelMarkersRef.current.push(pulseMarker);
      } else if (shelter) {
        priority = 3;
        const isFull = shelter.occupied >= shelter.capacity;
        el.className = `map-landmark-label ${isFull ? "landmark-target" : "landmark-water"}`;
        el.textContent = `🏠 ${n.label} (${shelter.occupied}/${shelter.capacity}${isFull ? " FULL" : ""})`;
      } else if (isSingleTarget) {
        priority = 4;
        el.className = "map-landmark-label landmark-target";
        el.textContent = `TARGET: ${n.label}`;
      } else {
        priority = isCurrent ? 3 : isReachable ? 2 : 1;
        el.className = `map-landmark-label ${
          isReachable ? "landmark-route-selected" : "landmark-route"
        }`;
        el.textContent = n.label;
      }

      const marker = new maplibregl.Marker({ element: el, anchor: "bottom", offset: [0, -11] })
        .setLngLat(n.coordinates)
        .addTo(map);
      labelMarkersRef.current.push(marker);
      labelEntriesRef.current.push({
        el,
        lngLat: n.coordinates,
        priority,
        anchor: "bottom",
      });
    }

    for (const ed of snapshot.edges) {
      if (!ed.discovered_hazard && !ed.drone_verified) continue;
      const mid = ed.geometry.coordinates[Math.floor(ed.geometry.coordinates.length / 2)];
      if (!mid || mid.length < 2) continue;
      const el = document.createElement("div");
      const isShallow = ed.discovered_hazard === "shallow_flood";
      const isHaz = ed.discovered_hazard && ed.discovered_hazard !== "clear";
      el.className = `map-landmark-label ${
        isShallow ? "landmark-target" : isHaz ? "landmark-closure" : "landmark-water"
      }`;
      el.textContent = isShallow
        ? "≈ SHALLOW (4×4 ONLY)"
        : isHaz
          ? `⚠ ${ed.discovered_hazard?.replace("_", " ").toUpperCase()}`
          : "✦ DRONE CLEAR";
      const marker = new maplibregl.Marker({ element: el, anchor: "center" })
        .setLngLat([mid[0], mid[1]])
        .addTo(map);
      labelMarkersRef.current.push(marker);
      labelEntriesRef.current.push({
        el,
        lngLat: [mid[0], mid[1]],
        priority: 3,
        anchor: "center",
      });
    }

    scheduleDeclutter();

    // Render all units (single primary convoy OR multi-unit Coordinator fleet!)
    const nodeMap = new Map(snapshot.nodes.map((n) => [n.id, n]));
    const unitsToRender =
      snapshot.state.units.length > 0
        ? snapshot.state.units.map((u) => ({
            id: u.id,
            icon: u.icon,
            name: u.name,
            nodeId: u.current_node_id,
            isActive: u.id === snapshot.state.active_unit_id,
          }))
        : [
            {
              id: "primary",
              icon: "🚐",
              name: snapshot.vehicle_name,
              nodeId: snapshot.state.current_node_id,
              isActive: true,
            },
          ];

    const keepIds = new Set(unitsToRender.map((u) => u.id));
    for (const [id, mk] of unitMarkersRef.current.entries()) {
      if (!keepIds.has(id)) {
        mk.remove();
        unitMarkersRef.current.delete(id);
      }
    }

    if (animFrameRef.current !== null) {
      cancelAnimationFrame(animFrameRef.current);
      animFrameRef.current = null;
    }

    for (const u of unitsToRender) {
      const node = nodeMap.get(u.nodeId);
      if (!node) continue;

      let marker = unitMarkersRef.current.get(u.id);
      if (!marker) {
        const el = document.createElement("div");
        el.className = "convoy-marker";
        el.title = u.name;
        el.innerHTML = `<span class="convoy-dot">${u.icon}</span>`;
        if (u.id !== "primary") {
          el.style.cursor = "pointer";
          el.addEventListener("click", (ev) => {
            ev.stopPropagation();
            if (!busyRef.current) onSelectUnitRef.current(u.id);
          });
        }
        marker = new maplibregl.Marker({ element: el, anchor: "center" })
          .setLngLat(node.coordinates)
          .addTo(map);
        unitMarkersRef.current.set(u.id, marker);
      }

      const el = marker.getElement();
      el.classList.toggle("convoy-marker-standby", !u.isActive);
      el.classList.remove("convoy-marker-hit");

      const movedThisUnit =
        snapshot.last_move &&
        ((snapshot.last_move.unit_id === null && u.id === "primary") ||
          snapshot.last_move.unit_id === u.id);

      if (movedThisUnit && snapshot.last_move && snapshot.last_move.coordinates.length >= 2) {
        const coords = snapshot.last_move.coordinates;
        const hitHazard = snapshot.last_move.hit_hazard;
        const durationMs = hitHazard ? 760 : 600;
        const startTs = performance.now();
        el.classList.toggle("convoy-marker-hit", hitHazard);
        const animMarker = marker;
        const finalCoords = node.coordinates;

        const step = (now: number) => {
          const rawT = Math.min(1, (now - startTs) / durationMs);
          const pathT = hitHazard
            ? rawT < 0.5
              ? rawT * 1.15
              : (1 - rawT) * 1.15
            : rawT;
          const pos = interpolateAlongLine(coords, Math.max(0, Math.min(1, pathT)));
          animMarker.setLngLat(pos);
          if (rawT < 1) {
            animFrameRef.current = requestAnimationFrame(step);
          } else {
            animMarker.setLngLat(finalCoords);
            el.classList.remove("convoy-marker-hit");
            animFrameRef.current = null;
          }
        };
        animFrameRef.current = requestAnimationFrame(step);
      } else {
        marker.setLngLat(node.coordinates);
      }
    }
  }, [snapshot, mapReady]);

  return (
    <section
      className="map-panel"
      aria-label="Interactive CriticalLink tactical road network map"
      data-testid="game-map"
    >
      <div className="map-toolbar">
        <div className="map-toggles">
          <span className="pill pill-synthetic">SYNTHETIC TACTICAL MAP</span>
          <span className="pill pill-replay" data-testid="map-storm-phase">
            {snapshot.storm_phase_label}
          </span>
          <label className="chip-toggle">
            <input
              type="checkbox"
              checked={enableWeatherFx}
              onChange={(e) => setEnableWeatherFx(e.target.checked)}
            />
            <span>Storm FX</span>
          </label>
          <label className="chip-toggle">
            <input
              type="checkbox"
              checked={enableOsmTiles}
              onChange={(e) => handleOsmEnabledChange(e.target.checked)}
            />
            <span>Online OSM basemap</span>
          </label>
          {enableOsmTiles && (
            <label
              className="osm-brightness-control"
              title="Adjust Online OSM basemap brightness"
            >
              <span>☀ {osmBrightness}%</span>
              <input
                type="range"
                min={20}
                max={100}
                step={5}
                value={osmBrightness}
                onChange={(e) => handleOsmBrightnessChange(Number(e.target.value))}
                aria-label="OSM basemap brightness"
                data-testid="osm-brightness-slider"
              />
            </label>
          )}
        </div>
        <div className="map-actions">
          {onToggleMapFocus && (
            <button
              type="button"
              className="btn-ghost"
              onClick={onToggleMapFocus}
              data-testid="focus-map-toggle"
            >
              {isMapFocused ? "⇄ Show Panels" : "↔ Expand Map"}
            </button>
          )}
          <button
            type="button"
            className="btn-ghost"
            onClick={() =>
              mapRef.current?.fitBounds(bounds, { padding: 48, duration: 350, maxZoom: 13.5 })
            }
          >
            Reset View
          </button>
        </div>
      </div>

      <div className={`map-stage ${shaking ? "map-stage-shake" : ""}`}>
        {mapError ? (
          <div className="map-fallback">
            <p>Map canvas unavailable: {mapError}</p>
          </div>
        ) : (
          <div ref={containerRef} className="map-canvas" />
        )}

        {enableWeatherFx && (
          <StormFxCanvas phase={snapshot.storm_phase} theme={theme} />
        )}

        {mapToast && (
          <div
            key={mapToast.id}
            className={`map-toast map-toast-${mapToast.tone}`}
            role="status"
            data-testid="map-tactical-toast"
          >
            {mapToast.text}
          </div>
        )}

        {hoverTelemetry && (
          <div
            className={`map-hover-card map-hover-${hoverTelemetry.tone}`}
            style={{ left: `${hoverTelemetry.x}px`, top: `${hoverTelemetry.y}px` }}
            role="tooltip"
            data-testid="map-hover-card"
          >
            <div className="map-hover-top">
              <strong>{hoverTelemetry.title}</strong>
              <span className="mini-badge">{hoverTelemetry.badge}</span>
            </div>
            {hoverTelemetry.lines.map((line, idx) => (
              <div key={idx} className="map-hover-line">
                {line}
              </div>
            ))}
            {hoverTelemetry.hint && <div className="map-hover-hint">{hoverTelemetry.hint}</div>}
          </div>
        )}

        <div className="map-overlay-banner map-overlay-bottom">
          <strong>Click glowing next-hop roads or junctions on the map to drive.</strong>
          {snapshot.state.units.length > 1
            ? " Click any unit marker (🚐 or 🚒) or fleet card to switch active vehicle."
            : " Flood polygons expand as the storm phase escalates — verify intel or fly your Scout Drone!"}
        </div>
      </div>

      <div className="map-footer">
        <div className="map-legend">
          <span className="legend-item">
            <span className="swatch swatch-flood" />
            <span>Accepted Flood Layer</span>
          </span>
          <span className="legend-item">
            <span className="swatch swatch-coverage" />
            <span>Satellite Swath</span>
          </span>
          <span className="legend-item">
            <span className="swatch swatch-claim" style={{ background: "#f59e0b" }} />
            <span>Potential Conflict / Shallow</span>
          </span>
          <span className="legend-item">
            <span className="swatch swatch-claim" style={{ background: "var(--road-clear)" }} />
            <span>No Mapped Overlap (Not Proof of Safety)</span>
          </span>
          <span className="legend-item">
            <span className="swatch swatch-claim" style={{ background: "#f43f5e" }} />
            <span>Discovered Hazard / SOS</span>
          </span>
        </div>
        <span>{snapshot.location_label}</span>
      </div>
    </section>
  );
}
