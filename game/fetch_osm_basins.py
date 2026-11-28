"""Fetch and simplify real OpenStreetMap (ODbL) road-network graphs for offline Daily Challenges.

Run manually when adding or refreshing regional basins:
    ~/dev/venvs/cassini/bin/python -m game.fetch_osm_basins

Runtime gameplay NEVER calls Overpass API — it loads preserved local JSON bundles from
`sample_data/game_osm/` for guaranteed offline-first deterministic play.
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

OVERPASS_ENDPOINTS = [
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]
USER_AGENT = "CriticalLink-EIP/0.7.0 (offline educational emergency routing demo)"
OUT_DIR = Path(__file__).resolve().parent.parent / "sample_data" / "game_osm"

BASIN_SPECS: list[dict[str, Any]] = [
    {
        "slug": "athlone_shannon",
        "name": "Athlone · River Shannon (OSM)",
        "county": "Co. Westmeath / Roscommon",
        "bbox": (53.404, -7.982, 53.444, -7.902),
        "river_center": (-7.942, 53.423),
        "highway_regex": "^(trunk|primary|secondary|tertiary|unclassified|trunk_link|primary_link|secondary_link)$",
    },
    {
        "slug": "carrick_on_shannon",
        "name": "Carrick-on-Shannon (OSM)",
        "county": "Co. Leitrim / Roscommon",
        "bbox": (53.924, -8.132, 53.964, -8.058),
        "river_center": (-8.095, 53.945),
        "highway_regex": "^(trunk|primary|secondary|tertiary|unclassified|primary_link|secondary_link)$",
    },
    {
        "slug": "ballinasloe_suck",
        "name": "Ballinasloe · River Suck (OSM)",
        "county": "Co. Galway",
        "bbox": (53.308, -8.265, 53.348, -8.185),
        "river_center": (-8.224, 53.329),
        "highway_regex": "^(trunk|primary|secondary|tertiary|unclassified|primary_link|secondary_link)$",
    },
    {
        "slug": "ennis_fergus",
        "name": "Ennis · River Fergus (OSM)",
        "county": "Co. Clare",
        "bbox": (52.824, -9.020, 52.862, -8.942),
        "river_center": (-8.982, 52.843),
        "highway_regex": "^(trunk|primary|secondary|tertiary|unclassified|primary_link|secondary_link)$",
    },
]


def _haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    r = 6371.0088
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(h), math.sqrt(1.0 - h))


def _line_km(coords: list[list[float]]) -> float:
    total = 0.0
    for a, b in zip(coords, coords[1:]):
        total += _haversine_km((a[0], a[1]), (b[0], b[1]))
    return total


def _simplify_coords(coords: list[list[float]], max_pts: int = 18) -> list[list[float]]:
    if len(coords) <= max_pts:
        return [[round(c[0], 5), round(c[1], 5)] for c in coords]
    step = (len(coords) - 1) / (max_pts - 1)
    out = [coords[round(i * step)] for i in range(max_pts)]
    out[0] = coords[0]
    out[-1] = coords[-1]
    return [[round(c[0], 5), round(c[1], 5)] for c in out]


def _query_overpass(bbox: tuple[float, float, float, float], hw_regex: str) -> dict[str, Any]:
    s, w, n, e = bbox
    query = (
        f'[out:json][timeout:20];'
        f'way["highway"~"{hw_regex}"]({s},{w},{n},{e});'
        f'out geom;'
    )
    data = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_err: Exception | None = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            req = urllib.request.Request(
                endpoint,
                data=data,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Overpass query failed across all endpoints: {last_err}")


def _extract_tactical_graph(spec: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    """Contract raw OSM ways into a compact, playable, 2-connected junction road graph."""
    osm_nodes: dict[int, tuple[float, float]] = {}
    ways: list[dict[str, Any]] = []
    for el in raw.get("elements", []):
        if el.get("type") == "node":
            osm_nodes[el["id"]] = (float(el["lon"]), float(el["lat"]))
        elif el.get("type") == "way" and len(el.get("nodes", [])) >= 2:
            geom = el.get("geometry", [])
            nds = el.get("nodes", [])
            if len(geom) == len(nds):
                for nid, pt in zip(nds, geom):
                    osm_nodes[nid] = (float(pt["lon"]), float(pt["lat"]))
            ways.append(el)

    # Count node incidence across ways to locate real road intersections
    node_way_count: dict[int, int] = defaultdict(int)
    for w in ways:
        nds = w["nodes"]
        for nid in set(nds):
            node_way_count[nid] += 1
        node_way_count[nds[0]] += 1
        node_way_count[nds[-1]] += 1

    # Split each way at intersection nodes into topological edges
    raw_edges: list[dict[str, Any]] = []
    for w in ways:
        nds = [nid for nid in w["nodes"] if nid in osm_nodes]
        if len(nds) < 2:
            continue
        tags = w.get("tags", {})
        road_name = tags.get("name") or tags.get("ref") or f"{tags.get('highway', 'road').title()} Link"
        road_ref = tags.get("ref")
        hw = tags.get("highway", "tertiary")
        if road_ref and road_ref not in road_name:
            display_label = f"{road_ref} · {road_name}"
        else:
            display_label = road_name

        split_indices = [0]
        for i in range(1, len(nds) - 1):
            if node_way_count[nds[i]] >= 2:
                split_indices.append(i)
        split_indices.append(len(nds) - 1)

        for a_idx, b_idx in zip(split_indices, split_indices[1:]):
            seg = nds[a_idx : b_idx + 1]
            if seg[0] == seg[-1]:
                continue
            coords = [[osm_nodes[nid][0], osm_nodes[nid][1]] for nid in seg]
            dist = _line_km(coords)
            if dist < 0.05:
                continue
            raw_edges.append(
                {
                    "u": seg[0],
                    "v": seg[-1],
                    "label": display_label,
                    "highway": hw,
                    "coords": coords,
                    "dist_km": dist,
                }
            )

    # Contract degree-2 intermediate nodes so edges represent meaningful multi-block corridors
    adj: dict[int, list[int]] = defaultdict(list)
    active_edges: dict[int, dict[str, Any]] = {}
    for idx, ed in enumerate(raw_edges):
        active_edges[idx] = ed
        adj[ed["u"]].append(idx)
        adj[ed["v"]].append(idx)

    # Keep largest connected component first
    visited_nodes: set[int] = set()
    best_comp: set[int] = set()
    for start_nid in list(adj.keys()):
        if start_nid in visited_nodes:
            continue
        comp: set[int] = set()
        q = deque([start_nid])
        while q:
            cur = q.popleft()
            if cur in comp:
                continue
            comp.add(cur)
            for eid in adj[cur]:
                ed = active_edges[eid]
                nxt = ed["v"] if ed["u"] == cur else ed["u"]
                if nxt not in comp:
                    q.append(nxt)
        visited_nodes |= comp
        if len(comp) > len(best_comp):
            best_comp = comp

    active_edges = {
        eid: ed
        for eid, ed in active_edges.items()
        if ed["u"] in best_comp and ed["v"] in best_comp
    }

    # Spatial grid clustering of tiny close intersections (~350m cells) to produce a crisp 9-12 junction tactical board
    # while keeping real OSM multi-vertex edge paths between junctions!
    def _rebuild_adj() -> dict[int, list[int]]:
        a: dict[int, list[int]] = defaultdict(list)
        for eid, ed in active_edges.items():
            a[ed["u"]].append(eid)
            a[ed["v"]].append(eid)
        return a

    # Merge degree-2 chains cleanly
    changed = True
    while changed:
        changed = False
        cur_adj = _rebuild_adj()
        # Only merge degree-2 chains while we still have plenty of junctions (> 18)
        if len(cur_adj) <= 18:
            break
        for nid, eids in list(cur_adj.items()):
            if len(eids) != 2:
                continue
            e1_id, e2_id = eids
            if e1_id not in active_edges or e2_id not in active_edges:
                continue
            e1, e2 = active_edges[e1_id], active_edges[e2_id]
            u1 = e1["u"] if e1["v"] == nid else e1["v"]
            u2 = e2["v"] if e2["u"] == nid else e2["u"]
            if u1 == u2:
                continue
            c1 = e1["coords"] if e1["v"] == nid else list(reversed(e1["coords"]))
            c2 = e2["coords"] if e2["u"] == nid else list(reversed(e2["coords"]))
            merged_coords = c1 + c2[1:]
            label = e1["label"] if e1["dist_km"] >= e2["dist_km"] else e2["label"]
            active_edges[e1_id] = {
                "u": u1,
                "v": u2,
                "label": label,
                "highway": e1["highway"],
                "coords": merged_coords,
                "dist_km": e1["dist_km"] + e2["dist_km"],
            }
            del active_edges[e2_id]
            changed = True
            break

    # Now pick a well-spaced 9-12 junction tactical backbone using greedy spatial hubs + real shortest paths!
    cur_adj = _rebuild_adj()
    all_nids = sorted(cur_adj.keys(), key=lambda n: len(cur_adj[n]), reverse=True)
    # Pick westernmost and easternmost well-connected nodes as anchor origin/dest
    lon_sorted = sorted(all_nids, key=lambda n: osm_nodes[n][0])
    west_anchor = lon_sorted[0]
    east_anchor = lon_sorted[-1]

    selected_hubs: list[int] = [west_anchor, east_anchor]
    for min_sep_km in (0.55, 0.35, 0.2):
        for nid in all_nids:
            if len(selected_hubs) >= 10:
                break
            if nid in selected_hubs:
                continue
            pt = osm_nodes[nid]
            if all(_haversine_km(pt, osm_nodes[h]) >= min_sep_km for h in selected_hubs):
                selected_hubs.append(nid)
        if len(selected_hubs) >= 8:
            break

    # Connect nearby hubs using real Dijkstra paths along OSM edges (ensuring genuine street geometry!)
    def _dijkstra(src: int, dst: int, forbidden_edges: set[int] | None = None) -> tuple[float, list[list[float]], str] | None:
        import heapq

        forb = forbidden_edges or set()
        dist_map: dict[int, float] = {src: 0.0}
        prev_edge: dict[int, tuple[int, int]] = {}
        pq: list[tuple[float, int]] = [(0.0, src)]
        while pq:
            d, cur = heapq.heappop(pq)
            if cur == dst:
                break
            if d > dist_map.get(cur, 1e9):
                continue
            for eid in cur_adj[cur]:
                if eid in forb:
                    continue
                ed = active_edges[eid]
                nxt = ed["v"] if ed["u"] == cur else ed["u"]
                nd = d + ed["dist_km"]
                if nd < dist_map.get(nxt, 1e9):
                    dist_map[nxt] = nd
                    prev_edge[nxt] = (cur, eid)
                    heapq.heappush(pq, (nd, nxt))
        if dst not in prev_edge:
            return None
        chain_eids: list[int] = []
        cur = dst
        while cur != src:
            p_node, eid = prev_edge[cur]
            chain_eids.append(eid)
            cur = p_node
        chain_eids.reverse()
        coords: list[list[float]] = []
        best_lbl = ""
        best_len = -1.0
        cur = src
        for eid in chain_eids:
            ed = active_edges[eid]
            seg_c = ed["coords"] if ed["u"] == cur else list(reversed(ed["coords"]))
            cur = ed["v"] if ed["u"] == cur else ed["u"]
            if not coords:
                coords.extend(seg_c)
            else:
                coords.extend(seg_c[1:])
            if ed["dist_km"] > best_len:
                best_len = ed["dist_km"]
                best_lbl = ed["label"]
        return dist_map[dst], _simplify_coords(coords), best_lbl

    # Build sparse planar-ish hub connections: each hub links to its 3 closest hubs if real OSM path exists
    hub_edges: list[dict[str, Any]] = []
    seen_pairs: set[tuple[int, int]] = set()
    for h in selected_hubs:
        neighbors = sorted(
            [o for o in selected_hubs if o != h],
            key=lambda o: _haversine_km(osm_nodes[h], osm_nodes[o]),
        )[:3]
        for nb in neighbors:
            pair = (min(h, nb), max(h, nb))
            if pair in seen_pairs:
                continue
            res = _dijkstra(pair[0], pair[1])
            if res is None:
                continue
            dist_km, coords, road_lbl = res
            if dist_km > 7.5:
                continue
            seen_pairs.add(pair)
            hub_edges.append(
                {
                    "u": pair[0],
                    "v": pair[1],
                    "road_name": road_lbl,
                    "distance_km": round(max(0.4, dist_km), 2),
                    "travel_time_min": max(3, min(10, round(dist_km * 1.9 + 1.5))),
                    "fuel_cost": 1 if dist_km < 2.6 else 2,
                    "coordinates": coords,
                }
            )

    # Give each hub a readable real street-based junction name from incident edges
    hub_names: dict[int, str] = {}
    id_map = {h: f"osm-n{i}" for i, h in enumerate(selected_hubs)}
    for idx, h in enumerate(selected_hubs):
        inc = [e["road_name"] for e in hub_edges if e["u"] == h or e["v"] == h]
        primary = inc[0] if inc else f"Junction {idx + 1}"
        short = primary.split("·")[0].strip() if "·" in primary else primary[:22]
        if h == west_anchor:
            hub_names[h] = f"West Staging ({short})"
        elif h == east_anchor:
            hub_names[h] = f"East Relief ({short})"
        else:
            hub_names[h] = f"{short} Jct #{idx}"

    # De-duplicate labels cleanly
    used_labels: dict[str, int] = defaultdict(int)
    nodes_out = []
    for h in selected_hubs:
        lbl = hub_names[h]
        used_labels[lbl] += 1
        if used_labels[lbl] > 1:
            lbl = f"{lbl} ({used_labels[lbl]})"
        nodes_out.append(
            {
                "id": id_map[h],
                "osm_node_id": h,
                "label": lbl,
                "role": "origin" if h == west_anchor else "destination" if h == east_anchor else "junction",
                "coordinates": [round(osm_nodes[h][0], 5), round(osm_nodes[h][1], 5)],
            }
        )

    edges_out = []
    for idx, ed in enumerate(hub_edges):
        edges_out.append(
            {
                "id": f"osm-e{idx}",
                "from_node": id_map[ed["u"]],
                "to_node": id_map[ed["v"]],
                "label": ed["road_name"],
                "distance_km": ed["distance_km"],
                "travel_time_min": ed["travel_time_min"],
                "fuel_cost": ed["fuel_cost"],
                "geometry": {"type": "LineString", "coordinates": ed["coordinates"]},
            }
        )

    return {
        "slug": spec["slug"],
        "name": spec["name"],
        "county": spec["county"],
        "licence": "© OpenStreetMap contributors (ODbL)",
        "source": "OpenStreetMap Overpass API (preserved offline bundle)",
        "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bbox": list(spec["bbox"]),
        "river_center": list(spec["river_center"]),
        "origin_node_id": id_map[west_anchor],
        "destination_node_id": id_map[east_anchor],
        "nodes": nodes_out,
        "edges": edges_out,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for spec in BASIN_SPECS:
        print(f"Fetching real OSM road network for {spec['name']}...")
        raw = _query_overpass(spec["bbox"], spec["highway_regex"])
        bundle = _extract_tactical_graph(spec, raw)
        out_path = OUT_DIR / f"{spec['slug']}.json"
        out_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        print(
            f"  Saved {out_path.name}: {len(bundle['nodes'])} junctions, "
            f"{len(bundle['edges'])} real OSM road links."
        )
        time.sleep(1.2)


if __name__ == "__main__":
    main()
