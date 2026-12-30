"""Convert heterogeneous spatial JSON records into WGS 84 GeoJSON."""

import copy
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path


def load_json(path):
    """Read UTF-8 JSON, including files with a byte-order mark."""
    def reject_constant(value):
        raise ValueError(f"Invalid JSON number: {value}")
    with open(path, encoding="utf-8-sig") as stream:
        return json.load(stream, parse_constant=reject_constant)


def save_json(path, data):
    """Write strict, human-readable JSON without modifying input data."""
    with open(path, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


MISSING = object()


def get_nested_item(data, path, default=None):
    """Resolve a dotted path; numeric segments index lists."""
    if not path:
        return data
    for key in path.split("."):
        if isinstance(data, dict) and key in data:
            data = data[key]
        elif isinstance(data, list) and key.isdigit() and int(key) < len(data):
            data = data[int(key)]
        else:
            return default
    return data


def find_list_of_items_path(data, current_path=""):
    """Find the first nonempty array of records, preferring FeatureCollection.features."""
    if isinstance(data, list) and data and all(isinstance(x, (dict, list)) for x in data):
        return current_path
    if isinstance(data, dict):
        keys = sorted(data, key=lambda k: k != "features")
        for key in keys:
            path = f"{current_path}.{key}" if current_path else key
            found = find_list_of_items_path(data[key], path)
            if found is not None:
                return found
    return None


def default_rule(data):
    """Suggest a rule using the structure of the first record."""
    path = find_list_of_items_path(data)
    items = get_nested_item(data, path) if path is not None else []
    item = items[0] if isinstance(items, list) and items else {}
    properties = {"mode": "from_properties", "path": "properties"} if isinstance(item, dict) and isinstance(item.get("properties"), dict) else {"mode": "all"}
    return {"path_to_array": path or "", "geometry_rule": {"mode": "geojson_geom", "path": "geometry", "order": "xy", "source_crs": "auto"}, "properties_rule": properties}


GEOMETRY_MODES = ("geojson_geom", "wkt", "coords", "lonlat")
PROPERTY_MODES = ("all", "from_properties", "from_list_first_obj", "kv_list", "map_by_index")


def validate_rule(rule):
    """Validate and normalize a rule, including legacy rules."""
    if not isinstance(rule, dict):
        raise ValueError("Each rule must be an object.")
    rule = copy.deepcopy(rule)
    path = rule.get("path_to_array", "")
    if not isinstance(path, str):
        raise ValueError("Array path must be a string.")
    g, p = rule.get("geometry_rule"), rule.get("properties_rule")
    if not isinstance(g, dict) or g.get("mode") not in GEOMETRY_MODES:
        raise ValueError("Unknown geometry extraction mode.")
    if not isinstance(p, dict) or p.get("mode") not in PROPERTY_MODES:
        raise ValueError("Unknown property extraction mode.")
    g.setdefault("path", "")
    g.setdefault("order", "yx" if g.get("invert_coords") or g.get("coords_order") == "latlon" else "xy")
    g.setdefault("source_crs", "auto")
    if g["order"] not in ("xy", "yx") or g["source_crs"] not in CRS_CHOICES:
        raise ValueError("Invalid coordinate order or source CRS.")
    for field in ("path", "lon_path", "lat_path"):
        if field in g and not isinstance(g[field], str):
            raise ValueError(f"{field} must be a string.")
    if g["mode"] == "lonlat" and not all(g.get(k) for k in ("lon_path", "lat_path")):
        raise ValueError("Both longitude/X and latitude/Y paths are required.")
    if g["mode"] == "coords":
        g.setdefault("geometry_type", "Point")
        if g["geometry_type"] not in GEOMETRY_TYPES:
            raise ValueError("Invalid coordinate array geometry type.")
    if p["mode"] == "map_by_index":
        mapping = p.get("mapping")
        if not isinstance(mapping, dict) or not mapping:
            raise ValueError("At least one index-to-name mapping is required.")
        normalized = {}
        for idx, name in mapping.items():
            if not str(idx).isdigit() or not isinstance(name, str) or not name.strip():
                raise ValueError("Use nonnegative integer indexes and nonempty field names.")
            if name in normalized.values():
                raise ValueError(f"Duplicate property name: {name}")
            canonical = str(int(idx))
            if canonical in normalized:
                raise ValueError(f"Duplicate index: {canonical}")
            normalized[canonical] = name
        p["mapping"] = normalized
    elif p["mode"] != "all" and not isinstance(p.get("path"), str):
        raise ValueError("Property path must be a string.")
    rule["path_to_array"] = path
    return rule


def save_rules(path, rules):
    if not isinstance(rules, list) or not rules:
        raise ValueError("At least one extraction rule is required.")
    save_json(path, {"version": 1, "rules": [validate_rule(r) for r in rules]})


def load_rules(path):
    data = load_json(path)
    if isinstance(data, dict) and data.get("version") != 1:
        raise ValueError("Unsupported rule file version.")
    rules = data.get("rules") if isinstance(data, dict) else data
    if not isinstance(rules, list) or not rules:
        raise ValueError("Rule file must contain a nonempty rules array.")
    return [validate_rule(r) for r in rules]


GEOMETRY_TYPES = ("Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon")


TOKEN = re.compile(r"\s*([(),]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?)")
WKT_HEADER = re.compile(r"^\s*(POINT|MULTIPOINT|LINESTRING|MULTILINESTRING|POLYGON|MULTIPOLYGON)(?:\s+(Z))?\s*(\(.*\))\s*$", re.I | re.S)


def parse_wkt_to_geojson_geometry(value):
    """Parse nonempty 2D/3D WKT geometries (not M, ZM or EWKT)."""
    if not isinstance(value, str):
        raise ValueError("WKT must be a string.")
    match = WKT_HEADER.fullmatch(value)
    if not match:
        raise ValueError("Unsupported or invalid WKT.")
    kind = next(k for k in GEOMETRY_TYPES if k.upper() == match[1].upper())
    body = match[3]
    tokens, pos = [], 0
    while pos < len(body):
        token = TOKEN.match(body, pos)
        if not token:
            raise ValueError("Invalid WKT coordinate.")
        # Consecutive numeric tokens must be separated by whitespace.
        if (tokens and tokens[-1] not in ("(", ")", ",")
                and token[1] not in ("(", ")", ",") and token.start(1) == pos):
            raise ValueError("WKT coordinates must be separated by whitespace.")
        tokens.append(token[1])
        pos = token.end()
        if not body[pos:].strip():
            break
    i = 0
    def group():
        nonlocal i
        if i >= len(tokens) or tokens[i] != "(":
            raise ValueError("Expected opening parenthesis in WKT.")
        i += 1
        result = []
        while True:
            if i < len(tokens) and tokens[i] == "(":
                result.append(group())
            else:
                point = []
                while i < len(tokens) and tokens[i] not in ("(", ")", ","):
                    point.append(float(tokens[i]))
                    i += 1
                if len(point) not in (2, 3) or (match[2] and len(point) != 3):
                    raise ValueError("WKT position must contain two or three numbers.")
                result.append(point)
            if i >= len(tokens):
                raise ValueError("Unclosed WKT group.")
            sep = tokens[i]
            i += 1
            if sep == ")":
                return result
            if sep != ",":
                raise ValueError("Expected comma in WKT.")
    coords = group()
    if i != len(tokens):
        raise ValueError("Unexpected trailing WKT tokens.")
    if kind == "Point":
        if len(coords) != 1:
            raise ValueError("POINT must contain one position.")
        coords = coords[0]
    elif kind == "MultiPoint":
        coords = [p[0] if len(p) == 1 and isinstance(p[0], list) else p for p in coords]
    return {"type": kind, "coordinates": coords}


CRS_CHOICES = ("auto", "EPSG:4326", "EPSG:3857")


def normalize_crs(value):
    if isinstance(value, dict):
        properties = value.get("properties")
        value = properties.get("name") if isinstance(properties, dict) else None
    if not isinstance(value, str):
        raise ValueError("Invalid CRS declaration.")
    value = value.upper().strip()
    if "CRS84" in value or re.search(r"EPSG(?::|/)+(?:0[:/])?4326$", value):
        return "EPSG:4326"
    if re.search(r"EPSG(?::|/)+(?:0[:/])?3857$", value):
        return "EPSG:3857"
    raise ValueError(f"Unsupported source CRS: {value}")


def source_crs(rule, *contexts):
    if rule["source_crs"] != "auto":
        return rule["source_crs"]
    for context in contexts:
        if isinstance(context, dict) and context.get("crs") is not None:
            return normalize_crs(context["crs"])
    return "EPSG:4326"


COORD_DEPTH = dict(zip(GEOMETRY_TYPES, (0, 1, 1, 2, 2, 3)))


def normalize_geometry(geometry, rule, *contexts):
    """Validate coordinate structure and convert EPSG:3857 to EPSG:4326."""
    if not isinstance(geometry, dict):
        raise ValueError("Geometry must be an object.")
    crs = source_crs(rule, geometry, *contexts)
    kind = geometry.get("type")
    if kind == "GeometryCollection":
        children = geometry.get("geometries")
        if not isinstance(children, list):
            raise ValueError("GeometryCollection must contain a geometries array.")
        return {"type": kind, "geometries": [normalize_geometry(g, rule, geometry, *contexts) for g in children]}
    if kind not in COORD_DEPTH:
        raise ValueError(f"Unsupported geometry type: {kind}")
    dimensions = set()
    def point(position):
        if not isinstance(position, (list, tuple)) or len(position) not in (2, 3):
            raise ValueError("A position must contain two or three coordinates.")
        if any(isinstance(v, bool) for v in position):
            raise ValueError("Boolean coordinates are not valid.")
        values = [float(v) for v in position]
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Coordinates must be finite.")
        dimensions.add(len(values))
        x, y = values[:2]
        if rule["order"] == "yx":
            x, y = y, x
        if crs == "EPSG:3857":
            radius = 6378137.0
            if abs(x) > math.pi * radius + 1e-6 or abs(y) > math.pi * radius + 1e-6:
                raise ValueError("Coordinates outside the Web Mercator bounds.")
            x, y = math.degrees(x / radius), math.degrees(math.atan(math.sinh(y / radius)))
        if abs(x) > 180 + 1e-9 or abs(y) > 90 + 1e-9:
            raise ValueError("Coordinates outside longitude/latitude bounds; check source CRS and order.")
        return [x, y, *values[2:]]
    def walk(coords, depth):
        if depth == 0:
            return point(coords)
        if not isinstance(coords, (list, tuple)) or not coords:
            raise ValueError("Invalid or empty coordinate array.")
        return [walk(c, depth - 1) for c in coords]
    coords = walk(geometry.get("coordinates"), COORD_DEPTH[kind])
    if len(dimensions) > 1:
        raise ValueError("Mixed coordinate dimensions.")
    def line(positions):
        if len(positions) < 2:
            raise ValueError("LineString needs at least two positions.")
    def polygon(rings):
        normalized = []
        for index, ring in enumerate(rings):
            if len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("Polygon rings need at least four positions and must be closed.")
            # Enforce GeoJSON right-hand rule. Unwrap longitude for dateline rings.
            xs = [ring[0][0]]
            for p in ring[1:]:
                xs.append(xs[-1] + (p[0] - xs[-1] + 180) % 360 - 180)
            x0, y0 = xs[0], ring[0][1]
            area = math.fsum((xs[j] - x0) * (ring[j + 1][1] - y0) - (xs[j + 1] - x0) * (ring[j][1] - y0) for j in range(len(ring) - 1))
            if area == 0:
                raise ValueError("Polygon ring has zero signed area.")
            normalized.append(list(reversed(ring)) if (area > 0) != (index == 0) else ring)
        return normalized
    if kind == "LineString":
        line(coords)
    elif kind == "MultiLineString":
        for positions in coords:
            line(positions)
    elif kind == "Polygon":
        coords = polygon(coords)
    elif kind == "MultiPolygon":
        coords = [polygon(p) for p in coords]
    return {"type": kind, "coordinates": coords}


def extract_geometry(item, rule, *contexts):
    g = rule["geometry_rule"]
    mode = g["mode"]
    raw = get_nested_item(item, g["path"], MISSING)
    if mode == "geojson_geom":
        geometry = raw
    elif mode == "wkt":
        geometry = parse_wkt_to_geojson_geometry(raw)
    elif mode == "coords":
        geometry = {"type": g["geometry_type"], "coordinates": raw}
    else:
        geometry = {"type": "Point", "coordinates": [get_nested_item(item, g["lon_path"], MISSING), get_nested_item(item, g["lat_path"], MISSING)]}
        # Named X/Y paths already specify the axis order.
        g = dict(g, order="xy")
    return normalize_geometry(geometry, g, item, *contexts)


def remove_nested_property(properties, path):
    """Remove only the actual geometry field, not its parent or sibling attributes."""
    if not path:
        return
    parts = path.split(".")
    parent = get_nested_item(properties, ".".join(parts[:-1]), MISSING)
    if isinstance(parent, dict):
        parent.pop(parts[-1], None)
    elif isinstance(parent, list) and parts[-1].isdigit() and int(parts[-1]) < len(parent):
        parent[int(parts[-1])] = None  # Preserve other source indexes.


def extract_properties(item, rule):
    p = rule["properties_rule"]
    mode = p["mode"]
    g = rule["geometry_rule"]
    path = g["path"]
    if mode == "all":
        if not isinstance(item, dict):
            raise ValueError("All-fields mode requires an object record.")
        props = copy.deepcopy(item)
        if g["mode"] != "lonlat":
            if not path:
                props.pop("coordinates", None)
                props.pop("geometries", None)
                props.pop("crs", None)
            else:
                remove_nested_property(props, path)
        return props
    if mode == "map_by_index":
        if not isinstance(item, list):
            raise ValueError("Index mapping requires an array record.")
        return {name: copy.deepcopy(item[int(idx)]) for idx, name in p["mapping"].items()
                if int(idx) < len(item) and not (g["mode"] != "lonlat" and path == idx)}
    props = get_nested_item(item, p["path"], MISSING)
    if props is MISSING:
        raise ValueError("Property path not found.")
    if mode == "from_list_first_obj":
        props = props[0] if isinstance(props, list) and props else MISSING
    elif mode == "kv_list":
        if not isinstance(props, list):
            raise ValueError("Key-value properties must be an array.")
        props = dict((key.strip(), val.strip()) for key, val in
                     (v.split(":", 1) for v in props if isinstance(v, str) and ":" in v))
    if not isinstance(props, dict):
        raise ValueError("Selected properties must form an object.")
    return copy.deepcopy(props)


@dataclass
class ConversionResult:
    collection: dict
    processed: int
    skipped: int
    errors: list


def convert(data, rules):
    """Apply independent extraction rules; report every failed record or invalid array path."""
    if not rules:
        raise ValueError("At least one extraction rule is required.")
    features, errors = [], []
    processed = skipped = 0
    for rule_index, raw_rule in enumerate(rules, 1):
        rule = validate_rule(raw_rule)
        items = get_nested_item(data, rule["path_to_array"], MISSING)
        if not isinstance(items, list):
            errors.append(f"Rule {rule_index}: array path not found or not an array.")
            continue
        parent_path = rule["path_to_array"].rpartition(".")[0]
        parent = get_nested_item(data, parent_path)
        for item_index, item in enumerate(items):
            processed += 1
            try:
                geometry = extract_geometry(item, rule, parent, data)
                props = extract_properties(item, rule)
                feature = {"type": "Feature", "geometry": geometry, "properties": props}
                if isinstance(item, dict) and isinstance(item.get("id"), (str, int, float)) and not isinstance(item.get("id"), bool):
                    feature["id"] = item["id"]
                features.append(feature)
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                skipped += 1
                errors.append(f"Rule {rule_index}, record {item_index}: {exc}")
    return ConversionResult({"type": "FeatureCollection", "features": features}, processed, skipped, errors)
