# NSPD GeoJSON Converter

A lightweight desktop application for converting heterogeneous spatial JSON data into GeoJSON, with configurable geometry and attribute extraction and support for coordinate reprojection.

## Background

The project was developed to simplify the processing of JSON exports from Russia's National Spatial Data System (NSPD). These exports may contain nested attributes, irregular data structures, or coordinates in Web Mercator (EPSG:3857). Such datasets often require additional processing before being used in GIS software or spatial analysis workflows.

Instead of writing a new parsing script for each dataset, the converter allows users to define reusable extraction rules through a graphical interface. Although initially designed for NSPD data, it also supports other JSON datasets with configurable spatial fields.

## Features

- Interactive JSON structure explorer with copyable field paths.
- Four geometry extraction modes: existing GeoJSON geometry, WKT, coordinate arrays, and separate X/Y fields.
- Configurable attribute extraction from nested objects, arrays, and key-value strings.
- Multiple extraction rules for a single input dataset.
- Automatic recognition of supported CRS declarations and conversion from EPSG:3857 to EPSG:4326.
- Configurable coordinate order (X/Y or Y/X).
- Geometry structure validation and a report of skipped records.
- Import and export of reusable extraction rules.
- No third-party Python packages required.

## Getting started

### Requirements

- Python 3.10 or newer is recommended. The automated tests have been run with Python 3.12.
- Tkinter, included with most desktop Python distributions. Some Linux distributions package it separately.

Confirm that Tkinter is available:

```bash
python -m tkinter
```

Download or clone this repository, open a terminal in the project directory, and run:

```bash
python gui.py
```

No dependency installation is required.

### Converting an NSPD export

1. Select **Browse...** and open the source JSON file.
2. Inspect the JSON structure and select the array containing the spatial records.
3. Select **Load rules...** and open [nspd_rules.json](nspd_rules.json), or select **Add** to create a custom extraction rule.
4. Check the geometry path, property path, source CRS, and coordinate order. The included NSPD preset expects a `features` array with `geometry` and `properties` fields.
5. Select **Convert and save...**. If invalid records are found, inspect the report and decide whether to export the valid features.
6. Save the result as a `.geojson` file and open it in QGIS or another application supporting GeoJSON.

The output is a GeoJSON FeatureCollection with coordinates in longitude, latitude order (WGS 84 / EPSG:4326). Original feature identifiers are retained when available.

## Extraction rules

An extraction rule describes the location of source records, their geometry, and the attributes to include in the result. Paths use dot-separated keys and numeric list indexes; for example, `data.features` or `properties.0`. An empty source array path selects a root-level array.

The following preset works with the included NSPD-style sample:

```json
{
  "version": 1,
  "rules": [
    {
      "path_to_array": "features",
      "geometry_rule": {
        "mode": "geojson_geom",
        "path": "geometry",
        "order": "xy",
        "source_crs": "auto"
      },
      "properties_rule": {
        "mode": "from_properties",
        "path": "properties"
      }
    }
  ]
}
```

| Geometry extraction mode | Description |
| --- | --- |
| Existing GeoJSON geometry | Reads a geometry object containing a type and coordinates, or a GeometryCollection. |
| WKT string | Reads geometry encoded as Well-Known Text. |
| Coordinate array | Uses a coordinate array and a user-selected geometry type. |
| Separate X/Y fields | Builds a Point from two specified fields. |

| Attribute extraction mode | Description |
| --- | --- |
| All source fields | Retains the source object's fields, excluding the extracted geometry where applicable. |
| Object at path | Extracts an attribute object from a specified path. |
| First object in array | Uses the first object in a specified array. |
| Key: Value strings | Converts a list of key-value strings into properties. |
| Map array indexes to names | Assigns property names to positional values. |

Supported coordinate-based geometry types are Point, MultiPoint, LineString, MultiLineString, Polygon, and MultiPolygon. GeometryCollection is supported for existing GeoJSON geometry objects.

Under **Source CRS**, select `auto`, `EPSG:4326`, or `EPSG:3857`. Automatic mode uses a supported CRS declaration when available and assumes EPSG:4326 if one is absent. If the source coordinates are projected or reversed and no metadata is present, configure the CRS or coordinate order manually.

## Example datasets

Two synthetic datasets are included for reproducible demonstrations.

| Input JSON | Extraction rules | Reference output |
| --- | --- | --- |
| [NSPD-style export](examples/nspd_demo.json) | [NSPD preset](nspd_rules.json) | [NSPD GeoJSON](examples/nspd_demo.geojson) |
| [Mixed spatial JSON](examples/mixed_demo.json) | [Mixed-format preset](examples/mixed_rules.json) | [Mixed GeoJSON](examples/mixed_demo.geojson) |

The first example demonstrates Polygon and MultiPolygon reprojection from EPSG:3857. The second demonstrates multiple extraction rules applied to different geometry and attribute formats in one dataset. The GeoJSON reference files can be opened directly in QGIS.

All example records are synthetic; no actual cadastral identifiers, addresses, or owner data are included.

See [example instructions](examples/README.md) for further details.

## Programmatic usage

The conversion logic is independent of the desktop interface and can also be imported directly into a Python workflow.

```python
from converter import load_json, load_rules, convert, save_json

data = load_json("examples/nspd_demo.json")
rules = load_rules("nspd_rules.json")

result = convert(data, rules)

print(f"Converted: {len(result.collection['features'])}")
print(f"Skipped: {result.skipped}")

for error in result.errors:
    print(error)

save_json("converted.geojson", result.collection)
```

## Project structure

```text
nspd-geojson-converter/
├── converter.py          # Conversion, validation, CRS transformation
├── gui.py                # Tkinter desktop interface
├── nspd_rules.json       # Reusable NSPD extraction preset
├── examples/             # Synthetic source data, rules, and reference outputs
├── tests/                # Unit and integration tests
├── README.md
├── LICENSE
└── .gitignore
```

## Testing

Run the automated tests from the root of the repository:

```bash
python -m unittest discover -v
```

The test suite covers conversion modes, CRS transformation, coordinate ordering, geometry structure, nested data extraction, rule serialization, error reporting, and end-to-end conversion against the reference datasets. All 32 automated tests pass on Python 3.12. The tests cover the conversion engine, not desktop UI interactions.

## Limitations

- Only EPSG:4326 and EPSG:3857 are currently supported as source coordinate reference systems.
- The WKT parser supports nonempty two- and three-dimensional coordinate-based geometries. EWKT, M/ZM coordinates, and WKT GeometryCollections are not supported.
- Geometry validation checks coordinate ranges, coordinate structure, polygon ring closure, and ring orientation. It does not provide full topological validation or repair.
- Input JSON is loaded into memory. Very large datasets may require a streaming implementation.
- The NSPD preset depends on the documented example structure; other exports may require custom rules.

The application is an independent utility and is not affiliated with or endorsed by NSPD. It processes existing local files and does not retrieve or scrape data from the service.

## License

This project is licensed under the [MIT License](LICENSE).
