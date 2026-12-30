"""Tkinter interface for the spatial JSON converter."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

import converter

GEOMETRY_LABELS = {
    "geojson_geom": "Existing GeoJSON geometry",
    "wkt": "WKT string",
    "coords": "Coordinate array",
    "lonlat": "Separate X / Y fields",
}
PROPERTY_LABELS = {
    "all": "All source fields",
    "from_properties": "Object at path",
    "from_list_first_obj": "First object in array",
    "kv_list": "Key: Value strings",
    "map_by_index": "Map array indexes to names",
}
ORDER_LABELS = {"xy": "X, Y (longitude, latitude)", "yx": "Y, X (latitude, longitude)"}


def selected_key(labels, value):
    return next(key for key, label in labels.items() if label == value)


class RuleEditor(tk.Toplevel):
    """Edit one extraction rule without changing it until validation succeeds."""

    def __init__(self, parent, rule):
        super().__init__(parent)
        self.title("Extraction rule")
        self.geometry("650x590")
        self.minsize(570, 520)
        self.result = None
        g, p = rule["geometry_rule"], rule["properties_rule"]
        self.array_path = tk.StringVar(value=rule["path_to_array"])
        self.geom_mode = tk.StringVar(value=GEOMETRY_LABELS[g["mode"]])
        self.geom_path = tk.StringVar(value=g.get("path", ""))
        self.lon_path = tk.StringVar(value=g.get("lon_path", ""))
        self.lat_path = tk.StringVar(value=g.get("lat_path", ""))
        self.geom_type = tk.StringVar(value=g.get("geometry_type", "Point"))
        self.order = tk.StringVar(value=ORDER_LABELS[g.get("order", "xy")])
        self.crs = tk.StringVar(value=g.get("source_crs", "auto"))
        self.props_mode = tk.StringVar(value=PROPERTY_LABELS[p["mode"]])
        self.props_path = tk.StringVar(value=p.get("path", ""))
        outer = ttk.Frame(self, padding=12)
        outer.pack(fill="both", expand=True)
        source = ttk.LabelFrame(outer, text="1. Source array", padding=10)
        source.pack(fill="x", pady=(0, 8))
        self.field(source, "Dotted path (blank = root)", self.array_path, 0)
        geometry = ttk.LabelFrame(outer, text="2. Geometry extraction", padding=10)
        geometry.pack(fill="x", pady=(0, 8))
        mode = self.field(geometry, "Mode", self.geom_mode, 0, list(GEOMETRY_LABELS.values()))
        mode.bind("<<ComboboxSelected>>", self.update_fields)
        self.geometry_fields = ttk.Frame(geometry)
        self.geometry_fields.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.path_row = self.field(self.geometry_fields, "Geometry path / index", self.geom_path, 0)
        self.lon_row = self.field(self.geometry_fields, "X / longitude path", self.lon_path, 1)
        self.lat_row = self.field(self.geometry_fields, "Y / latitude path", self.lat_path, 2)
        self.type_row = self.field(self.geometry_fields, "Geometry type", self.geom_type, 3, converter.GEOMETRY_TYPES)
        self.order_row = self.field(self.geometry_fields, "Coordinate order", self.order, 4, list(ORDER_LABELS.values()))
        self.field(geometry, "Source CRS", self.crs, 2, converter.CRS_CHOICES)
        ttk.Label(geometry, text="Auto: read the source CRS; if absent, assume EPSG:4326. Output: EPSG:4326.", wraplength=565).grid(row=3, column=0, columnspan=2, sticky="w", pady=4)
        props = ttk.LabelFrame(outer, text="3. Property extraction", padding=10)
        props.pack(fill="both", expand=True)
        mode = self.field(props, "Mode", self.props_mode, 0, list(PROPERTY_LABELS.values()))
        mode.bind("<<ComboboxSelected>>", self.update_fields)
        self.prop_path_row = self.field(props, "Property path / index", self.props_path, 1)
        self.mapping_frame = ttk.Frame(props)
        self.mapping_frame.grid(row=2, column=0, columnspan=2, sticky="nsew")
        props.rowconfigure(2, weight=1)
        ttk.Label(self.mapping_frame, text="One mapping per line: index:field_name").pack(anchor="w")
        self.mapping = tk.Text(self.mapping_frame, height=4, wrap="none")
        self.mapping.pack(fill="both", expand=True)
        self.mapping.insert("1.0", "\n".join(f"{k}:{v}" for k, v in p.get("mapping", {}).items()))
        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right", padx=5)
        ttk.Button(buttons, text="Save rule", command=self.save).pack(side="right")
        self.update_fields()
        self.transient(parent)
        self.grab_set()
        self.focus_set()

    @staticmethod
    def field(parent, label, variable, row, choices=None):
        parent.columnconfigure(1, weight=1)
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)
        widget = ttk.Entry(parent, textvariable=variable) if choices is None else ttk.Combobox(parent, textvariable=variable, values=choices, state="readonly")
        widget.grid(row=row, column=1, sticky="ew", pady=3)
        return widget

    @staticmethod
    def show_row(widget, visible):
        parent = widget.master
        # grid_info is lost after grid_remove, so retain the matching label.
        if not hasattr(widget, "_row_widgets"):
            row = int(widget.grid_info()["row"])
            widget._row_widgets = parent.grid_slaves(row=row)
        for child in widget._row_widgets:
            child.grid() if visible else child.grid_remove()

    def update_fields(self, event=None):
        mode = selected_key(GEOMETRY_LABELS, self.geom_mode.get())
        self.show_row(self.path_row, mode != "lonlat")
        self.show_row(self.lon_row, mode == "lonlat")
        self.show_row(self.lat_row, mode == "lonlat")
        self.show_row(self.type_row, mode == "coords")
        self.show_row(self.order_row, mode != "lonlat")
        mode = selected_key(PROPERTY_LABELS, self.props_mode.get())
        self.show_row(self.prop_path_row, mode not in ("all", "map_by_index"))
        if mode == "map_by_index":
            self.mapping_frame.grid()
        else:
            self.mapping_frame.grid_remove()

    def save(self):
        try:
            mode = selected_key(GEOMETRY_LABELS, self.geom_mode.get())
            g = {"mode": mode, "path": self.geom_path.get().strip(), "order": selected_key(ORDER_LABELS, self.order.get()), "source_crs": self.crs.get()}
            if mode == "lonlat":
                g.update(lon_path=self.lon_path.get().strip(), lat_path=self.lat_path.get().strip())
            elif mode == "coords":
                g["geometry_type"] = self.geom_type.get()
            p = {"mode": selected_key(PROPERTY_LABELS, self.props_mode.get())}
            if p["mode"] == "map_by_index":
                mapping = {}
                for line in self.mapping.get("1.0", "end").splitlines():
                    if not line.strip():
                        continue
                    index, sep, name = line.partition(":")
                    if not sep or not index.strip().isdigit() or not name.strip():
                        raise ValueError("Each mapping must use index:field_name.")
                    index = str(int(index.strip()))
                    if index in mapping:
                        raise ValueError(f"Duplicate index: {index}")
                    mapping[index] = name.strip()
                p["mapping"] = mapping
            elif p["mode"] != "all":
                p["path"] = self.props_path.get().strip()
            self.result = converter.validate_rule({"path_to_array": self.array_path.get().strip(), "geometry_rule": g, "properties_rule": p})
        except ValueError as exc:
            messagebox.showerror("Invalid rule", str(exc), parent=self)
            return
        self.destroy()


class MainApp:
    """Browse source data, manage reusable rules and export GeoJSON."""

    def __init__(self, root):
        self.root = root
        root.title("Spatial JSON to GeoJSON Converter")
        root.geometry("850x660")
        root.minsize(700, 520)
        self.data = None
        self.source = None
        self.rules = []
        self.tree_values = {}
        self.file_path = tk.StringVar(value="No JSON file selected")
        self.status = tk.StringVar(value="Select a JSON file to begin.")
        frame = ttk.Frame(root, padding=12)
        frame.pack(fill="both", expand=True)
        file_section = ttk.LabelFrame(frame, text="1. Source JSON", padding=8)
        file_section.pack(fill="x")
        ttk.Entry(file_section, textvariable=self.file_path, state="readonly").pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(file_section, text="Browse...", command=self.browse).pack(side="right")
        preview = ttk.LabelFrame(frame, text="JSON structure — double-click to copy a path", padding=8)
        preview.pack(fill="both", expand=True, pady=8)
        self.tree = ttk.Treeview(preview, columns=("value",))
        self.tree.heading("#0", text="Key / Index")
        self.tree.heading("value", text="Value")
        self.tree.column("#0", width=285)
        bar = ttk.Scrollbar(preview, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewOpen>>", self.expand_node)
        self.tree.bind("<Double-1>", self.copy_path)
        rules_frame = ttk.LabelFrame(frame, text="2. Extraction rules", padding=8)
        rules_frame.pack(fill="x")
        self.listbox = tk.Listbox(rules_frame, height=7, exportselection=False)
        self.listbox.pack(side="left", fill="both", expand=True, padx=(0, 8))
        actions = ttk.Frame(rules_frame)
        actions.pack(side="right")
        for label, handler in [("Add", self.add_rule), ("Edit", self.edit_rule), ("Delete", self.delete_rule), ("Load rules...", self.import_rules), ("Save rules...", self.export_rules)]:
            ttk.Button(actions, text=label, command=handler).pack(fill="x", pady=2)
        footer = ttk.Frame(frame)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.status, wraplength=520).pack(side="left", fill="x", expand=True)
        ttk.Button(footer, text="Convert and save...", command=self.convert).pack(side="right")

    def browse(self):
        path = filedialog.askopenfilename(title="Open JSON", filetypes=[("JSON files", "*.json *.geojson"), ("All files", "*.*")])
        if not path:
            return
        try:
            data = converter.load_json(path)
        except (OSError, ValueError, UnicodeError) as exc:
            messagebox.showerror("Could not open JSON", str(exc))
            return
        self.data, self.source = data, Path(path)
        self.file_path.set(path)
        self.tree.delete(*self.tree.get_children())
        self.tree_values.clear()
        self.insert_children("", data, "")
        self.status.set("JSON loaded. Existing extraction rules are retained.")

    def insert_children(self, parent, data, path):
        items = data.items() if isinstance(data, dict) else enumerate(data) if isinstance(data, list) else []
        for key, value in items:
            child_path = f"{path}.{key}" if path else str(key)
            is_container = isinstance(value, (dict, list))
            label = f"[{key}]" if isinstance(data, list) else str(key)
            display = f"{len(value)} items" if is_container else str(value)
            node = self.tree.insert(parent, "end", text=label, values=(display[:250],))
            self.tree_values[node] = (child_path, value)
            if is_container and value:
                self.tree.insert(node, "end", text="Loading...")

    def expand_node(self, event=None):
        node = self.tree.focus()
        if node not in self.tree_values:
            return
        children = self.tree.get_children(node)
        if len(children) == 1 and children[0] not in self.tree_values:
            self.tree.delete(children[0])
            path, data = self.tree_values[node]
            self.insert_children(node, data, path)

    def copy_path(self, event):
        node = self.tree.identify_row(event.y)
        if node in self.tree_values:
            path, _ = self.tree_values[node]
            self.root.clipboard_clear()
            self.root.clipboard_append(path)
            self.status.set(f"Copied path: {path}")

    def refresh_rules(self):
        self.listbox.delete(0, "end")
        for number, rule in enumerate(self.rules, 1):
            path = rule["path_to_array"] or "(root array)"
            self.listbox.insert("end", f"{number}. {path} | {GEOMETRY_LABELS[rule['geometry_rule']['mode']]}")

    def add_rule(self):
        if self.source is None:
            messagebox.showwarning("Source required", "Open a JSON file first.")
            return
        editor = RuleEditor(self.root, converter.default_rule(self.data))
        self.root.wait_window(editor)
        if editor.result:
            self.rules.append(editor.result)
            self.refresh_rules()

    def edit_rule(self):
        selected = self.listbox.curselection()
        if not selected:
            return
        index = selected[0]
        editor = RuleEditor(self.root, self.rules[index])
        self.root.wait_window(editor)
        if editor.result:
            self.rules[index] = editor.result
            self.refresh_rules()
            self.listbox.selection_set(index)

    def delete_rule(self):
        selected = self.listbox.curselection()
        if selected and messagebox.askyesno("Delete rule", "Delete the selected extraction rule?"):
            self.rules.pop(selected[0])
            self.refresh_rules()

    def import_rules(self):
        path = filedialog.askopenfilename(title="Load rules", filetypes=[("JSON files", "*.json")])
        if not path:
            return
        try:
            rules = converter.load_rules(path)
            if self.rules and not messagebox.askyesno("Replace rules", "Replace the existing rules with the loaded rules?"):
                return
            self.rules = rules
            self.refresh_rules()
            self.status.set(f"Loaded {len(rules)} rules.")
        except (OSError, ValueError, UnicodeError) as exc:
            messagebox.showerror("Could not load rules", str(exc))

    def export_rules(self):
        if not self.rules:
            messagebox.showwarning("No rules", "Add at least one rule first.")
            return
        path = filedialog.asksaveasfilename(title="Save rules", defaultextension=".json", filetypes=[("JSON files", "*.json")])
        if not path:
            return
        try:
            if self.source and Path(path).resolve() == self.source.resolve():
                raise ValueError("Rules cannot overwrite the source JSON.")
            converter.save_rules(path, self.rules)
            self.status.set(f"Saved {len(self.rules)} rules.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not save rules", str(exc))

    def convert(self):
        if self.source is None or not self.rules:
            messagebox.showwarning("Missing input", "Open a JSON file and add or load extraction rules.")
            return
        self.status.set("Converting...")
        self.root.update_idletasks()
        try:
            result = converter.convert(self.data, self.rules)
            count = len(result.collection["features"])
            summary = f"Processed: {result.processed} | Converted: {count} | Skipped: {result.skipped}"
            self.status.set(summary)
            if result.errors:
                if not self.show_errors(result, summary):
                    return
            if not count:
                messagebox.showwarning("No valid features", "No features were converted. Check the extraction rules.")
                return
            path = filedialog.asksaveasfilename(title="Save GeoJSON", defaultextension=".geojson", filetypes=[("GeoJSON files", "*.geojson")])
            if not path:
                return
            if Path(path).resolve() == self.source.resolve():
                raise ValueError("Output cannot overwrite the source JSON.")
            converter.save_json(path, result.collection)
            messagebox.showinfo("Conversion complete", summary + f"\n\nSaved to:\n{path}")
        except (OSError, ValueError, TypeError) as exc:
            self.status.set("Conversion failed.")
            messagebox.showerror("Conversion failed", str(exc))

    def show_errors(self, result, summary):
        """Show every rejected record before the user decides whether to export."""
        window = tk.Toplevel(self.root)
        window.title("Conversion report")
        window.geometry("760x420")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=summary).pack(anchor="w", pady=(0, 6))
        text = tk.Text(frame, wrap="word")
        text.pack(fill="both", expand=True)
        text.insert("1.0", "\n".join(result.errors))
        text.configure(state="disabled")
        decision = [False]
        def confirm():
            decision[0] = True
            window.destroy()
        ttk.Button(frame, text="Cancel", command=window.destroy).pack(side="right", pady=8)
        if result.collection["features"]:
            ttk.Button(frame, text="Export valid features", command=confirm).pack(side="right", pady=8, padx=8)
        window.transient(self.root)
        window.grab_set()
        self.root.wait_window(window)
        return decision[0]


def main():
    root = tk.Tk()
    MainApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
