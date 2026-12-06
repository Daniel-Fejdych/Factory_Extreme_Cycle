#!/usr/bin/env python3
"""
Factory Config Editor
=====================
A small Tkinter GUI for editing the Factory Builder configuration file
(``factory_config.txt``).

It understands the three sections of the file:

    [resources]   one resource name per line
    [recipes]     name: output=<res>, input=<res>:<n>, ..., time=<ticks>
    [buildings]   key: class=<Class>, display=<name>, color=r:g:b,
                       hotkey=<k>, cost=<res>:<n>, <extra>=<value>, ...

and lets you load, add, change and remove entries in each of them.

Only the standard library is required (tkinter, which ships with CPython).
Run with:  python factory_config_editor.py
"""

import os
import re
import tkinter as tk
from tkinter import (ttk, filedialog, messagebox, simpledialog,
                     colorchooser)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
CONFIG_FILE = "factory_config.txt"

BUILDING_CLASSES = ["Belt", "Miner", "Assembler", "Splitter",
                    "Merger", "Chest", "Sink", "InventoryInput"]

SECTION_RE = re.compile(r"^\[([^\]]+)\]$")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


# ===========================================================================
# Parsing / serialising
# ===========================================================================
def _to_int(text, default=None):
    """Convert *text* to int, returning *default* on failure."""
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return default


def parse_recipe(line):
    """Parse ``name: output=x, input=y:n, time=t`` into a dict."""
    if ":" not in line:
        return None
    name, rest = line.split(":", 1)
    name = name.strip()
    if not name:
        return None

    recipe = {"name": name, "output": "", "inputs": [], "time": 1}
    for part in rest.split(","):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip().lower()
        value = value.strip()

        if key == "output":
            recipe["output"] = value
        elif key == "input":
            if ":" in value:
                res, cnt = value.split(":", 1)
                recipe["inputs"].append([res.strip(), _to_int(cnt, 1)])
            else:
                recipe["inputs"].append([value, 1])
        elif key == "time":
            recipe["time"] = _to_int(value, 1)
    return recipe


def parse_building(line):
    """Parse ``key: class=..., display=..., cost=res:n, ...`` into a dict."""
    if ":" not in line:
        return None
    key, rest = line.split(":", 1)
    key = key.strip()
    if not key:
        return None

    building = {
        "key": key,
        "class": "Belt",
        "display": key,
        "color": "128:128:128",
        "hotkey": "",
        "cost": ["", 1],
        "params": [],          # list of [name, value] for unknown keys
    }

    for part in rest.split(","):
        part = part.strip()
        if not part or "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip()
        v = v.strip()
        kl = k.lower()

        if kl == "class":
            building["class"] = v
        elif kl == "display":
            building["display"] = v
        elif kl == "color":
            building["color"] = v
        elif kl == "hotkey":
            building["hotkey"] = v
        elif kl == "cost":
            if ":" in v:
                res, cnt = v.rsplit(":", 1)
                building["cost"] = [res.strip(), _to_int(cnt, 1)]
            else:
                building["cost"] = [v, 1]
        else:
            building["params"].append([k, v])
    return building


def parse_config(path):
    """Read a config file and return (resources, recipes, buildings)."""
    resources, recipes, buildings = [], [], []
    section = None

    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue

            match = SECTION_RE.match(line)
            if match:
                section = match.group(1).strip().lower()
                continue

            if section == "resources":
                resources.append(line)
            elif section == "recipes":
                recipe = parse_recipe(line)
                if recipe:
                    recipes.append(recipe)
            elif section == "buildings":
                building = parse_building(line)
                if building:
                    buildings.append(building)

    return resources, recipes, buildings


HEADER = """\
# =====================================================================
# Factory Builder configuration file
# ---------------------------------------------------------------------
# Lines starting with '#' are comments. Blank lines are ignored.
# Sections are marked with [section_name].
# ====================================================================="""


def serialize_config(resources, recipes, buildings):
    """Turn the three data structures back into file text."""
    out = [HEADER, "", "[resources]"]
    out.extend(resources)

    out.extend(["", "[recipes]"])
    for rec in recipes:
        parts = [f"output={rec['output']}"]
        parts.extend(f"input={res}:{cnt}" for res, cnt in rec["inputs"])
        parts.append(f"time={rec['time']}")
        out.append(f"{rec['name']}: " + ", ".join(parts))

    out.extend(["", "[buildings]"])
    for bld in buildings:
        parts = [f"class={bld['class']}",
                 f"display={bld['display']}",
                 f"color={bld['color']}"]
        if bld["hotkey"]:
            parts.append(f"hotkey={bld['hotkey']}")
        if bld["cost"][0]:
            parts.append(f"cost={bld['cost'][0]}:{bld['cost'][1]}")
        parts.extend(f"{k}={v}" for k, v in bld["params"])
        out.append(f"{bld['key']}: " + ", ".join(parts))

    return "\n".join(out) + "\n"


# ===========================================================================
# Modal dialog base class
# ===========================================================================
class _Dialog(tk.Toplevel):
    """Base class for the recipe / building editors."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.title(title)
        self.result = None
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda _e: self.cancel())

        self.body = ttk.Frame(self, padding=12)
        self.body.pack(fill="both", expand=True)

    def finish_layout(self):
        bar = ttk.Frame(self.body)
        bar.grid(row=99, column=0, columnspan=3, sticky="e", pady=(14, 0))
        ttk.Button(bar, text="Cancel", command=self.cancel).pack(side="right")
        ttk.Button(bar, text="OK", command=self.ok).pack(side="right", padx=(0, 6))

        self.wait_visibility()
        self.grab_set()
        self.focus_force()

    def ok(self):                                    # pragma: no cover
        raise NotImplementedError

    def cancel(self):
        self.result = None
        self.destroy()


# ===========================================================================
# Recipe editor dialog
# ===========================================================================
class RecipeDialog(_Dialog):
    def __init__(self, parent, app, recipe=None):
        super().__init__(parent, "Edit Recipe" if recipe else "New Recipe")
        self.app = app
        self._inputs = []            # [[resource, count], ...]

        self.name_var = tk.StringVar(value=recipe["name"] if recipe else "")
        self.output_var = tk.StringVar(value=recipe["output"] if recipe else "")
        self.time_var = tk.StringVar(value=str(recipe["time"]) if recipe else "60")

        row = 0
        ttk.Label(self.body, text="Name").grid(row=row, column=0, sticky="e",
                                               padx=(0, 8), pady=3)
        ttk.Entry(self.body, textvariable=self.name_var,
                  width=36).grid(row=row, column=1, columnspan=2, sticky="w")

        row += 1
        ttk.Label(self.body, text="Output").grid(row=row, column=0, sticky="e",
                                                 padx=(0, 8), pady=3)
        ttk.Combobox(self.body, textvariable=self.output_var,
                     values=app.resources, width=33).grid(
                         row=row, column=1, columnspan=2, sticky="w")

        row += 1
        ttk.Label(self.body, text="Time (ticks)").grid(row=row, column=0, sticky="e",
                                                       padx=(0, 8), pady=3)
        ttk.Entry(self.body, textvariable=self.time_var,
                  width=12).grid(row=row, column=1, sticky="w")

        row += 1
        ttk.Label(self.body, text="Inputs").grid(row=row, column=0, sticky="ne",
                                                 padx=(0, 8), pady=(10, 3))
        self.tree = ttk.Treeview(self.body, columns=("res", "cnt"),
                                 show="headings", height=5, selectmode="browse")
        self.tree.heading("res", text="Resource")
        self.tree.heading("cnt", text="Count")
        self.tree.column("res", width=200, anchor="w")
        self.tree.column("cnt", width=70, anchor="center")
        self.tree.grid(row=row, column=1, columnspan=2, sticky="ew")

        row += 1
        adder = ttk.Frame(self.body)
        adder.grid(row=row, column=1, columnspan=2, sticky="w", pady=(4, 0))
        self.in_res = ttk.Combobox(adder, values=app.resources, width=22)
        self.in_res.pack(side="left")
        self.in_cnt = ttk.Entry(adder, width=6)
        self.in_cnt.insert(0, "1")
        self.in_cnt.pack(side="left", padx=4)
        ttk.Button(adder, text="Add", width=7,
                   command=self.add_input).pack(side="left")
        ttk.Button(adder, text="Remove", width=8,
                   command=self.remove_input).pack(side="left", padx=4)

        if recipe:
            for res, cnt in recipe["inputs"]:
                self._inputs.append([res, cnt])

        self._refresh_inputs()
        self.finish_layout()

    # -- helpers ---------------------------------------------------------
    def _refresh_inputs(self):
        self.tree.delete(*self.tree.get_children())
        for res, cnt in self._inputs:
            self.tree.insert("", "end", values=(res, cnt))

    def add_input(self):
        res = self.in_res.get().strip()
        if not res:
            messagebox.showwarning("Missing resource",
                                   "Enter or pick a resource name first.",
                                   parent=self)
            return
        cnt = _to_int(self.in_cnt.get())
        if cnt is None or cnt < 1:
            messagebox.showwarning("Invalid count",
                                   "The count must be a positive integer.",
                                   parent=self)
            return
        self._inputs.append([res, cnt])
        self._refresh_inputs()
        self.in_cnt.delete(0, "end")
        self.in_cnt.insert(0, "1")

    def remove_input(self):
        sel = self.tree.selection()
        if not sel:
            return
        del self._inputs[self.tree.index(sel[0])]
        self._refresh_inputs()

    # -- OK --------------------------------------------------------------
    def ok(self):
        name = self.name_var.get().strip()
        output = self.output_var.get().strip()
        ticks = _to_int(self.time_var.get())

        if not name:
            messagebox.showerror("Invalid recipe",
                                 "The recipe name cannot be empty.", parent=self)
            return
        if not output:
            messagebox.showerror("Invalid recipe",
                                 "The output resource cannot be empty.",
                                 parent=self)
            return
        if ticks is None or ticks <= 0:
            messagebox.showerror("Invalid recipe",
                                 "Time must be a positive integer.", parent=self)
            return

        self.result = {
            "name": name,
            "output": output,
            "inputs": [list(i) for i in self._inputs],
            "time": ticks,
        }
        self.destroy()


# ===========================================================================
# Building editor dialog
# ===========================================================================
class BuildingDialog(_Dialog):
    def __init__(self, parent, app, building=None):
        super().__init__(parent, "Edit Building" if building else "New Building")
        self.app = app
        self._params = []            # [[name, value], ...]

        self.key_var = tk.StringVar(value=building["key"] if building else "")
        self.class_var = tk.StringVar(value=building["class"] if building else "Belt")
        self.display_var = tk.StringVar(value=building["display"] if building else "")
        self.color_var = tk.StringVar(value=building["color"] if building else "128:128:128")
        self.hotkey_var = tk.StringVar(value=building["hotkey"] if building else "")
        self.cost_res_var = tk.StringVar(value=building["cost"][0] if building else "")
        self.cost_cnt_var = tk.StringVar(value=str(building["cost"][1]) if building else "1")

        row = 0
        self._label("Key").grid(row=row, column=0, sticky="e", padx=(0, 8), pady=3)
        ttk.Entry(self.body, textvariable=self.key_var, width=36).grid(
            row=row, column=1, columnspan=2, sticky="w")

        row += 1
        self._label("Class").grid(row=row, column=0, sticky="e", padx=(0, 8), pady=3)
        ttk.Combobox(self.body, textvariable=self.class_var,
                     values=BUILDING_CLASSES, state="readonly", width=33).grid(
                         row=row, column=1, columnspan=2, sticky="w")

        row += 1
        self._label("Display").grid(row=row, column=0, sticky="e", padx=(0, 8), pady=3)
        ttk.Entry(self.body, textvariable=self.display_var, width=36).grid(
            row=row, column=1, columnspan=2, sticky="w")

        row += 1
        self._label("Color (r:g:b)").grid(row=row, column=0, sticky="e",
                                          padx=(0, 8), pady=3)
        ttk.Entry(self.body, textvariable=self.color_var, width=14).grid(
            row=row, column=1, sticky="w")
        ttk.Button(self.body, text="Pick…", width=8,
                   command=self.pick_color).grid(row=row, column=2, sticky="w", padx=4)

        row += 1
        self._label("Hotkey").grid(row=row, column=0, sticky="e", padx=(0, 8), pady=3)
        ttk.Entry(self.body, textvariable=self.hotkey_var, width=8).grid(
            row=row, column=1, sticky="w")

        row += 1
        self._label("Cost").grid(row=row, column=0, sticky="e", padx=(0, 8), pady=3)
        cost_row = ttk.Frame(self.body)
        cost_row.grid(row=row, column=1, columnspan=2, sticky="w")
        ttk.Combobox(cost_row, textvariable=self.cost_res_var,
                     values=app.resources, width=22).pack(side="left")
        ttk.Entry(cost_row, textvariable=self.cost_cnt_var, width=6).pack(
            side="left", padx=4)

        row += 1
        self._label("Extra params").grid(row=row, column=0, sticky="ne",
                                         padx=(0, 8), pady=(10, 3))
        self.tree = ttk.Treeview(self.body, columns=("k", "v"),
                                 show="headings", height=4, selectmode="browse")
        self.tree.heading("k", text="Parameter")
        self.tree.heading("v", text="Value")
        self.tree.column("k", width=160, anchor="w")
        self.tree.column("v", width=160, anchor="w")
        self.tree.grid(row=row, column=1, columnspan=2, sticky="ew")

        row += 1
        adder = ttk.Frame(self.body)
        adder.grid(row=row, column=1, columnspan=2, sticky="w", pady=(4, 0))
        self.p_key = ttk.Entry(adder, width=18)
        self.p_key.pack(side="left")
        self.p_val = ttk.Entry(adder, width=18)
        self.p_val.pack(side="left", padx=4)
        ttk.Button(adder, text="Add", width=7,
                   command=self.add_param).pack(side="left")
        ttk.Button(adder, text="Remove", width=8,
                   command=self.remove_param).pack(side="left", padx=4)

        if building:
            for k, v in building["params"]:
                self._params.append([k, v])

        self._refresh_params()
        self.finish_layout()

    def _label(self, text):
        return ttk.Label(self.body, text=text)

    # -- helpers ---------------------------------------------------------
    def _refresh_params(self):
        self.tree.delete(*self.tree.get_children())
        for k, v in self._params:
            self.tree.insert("", "end", values=(k, v))

    def add_param(self):
        key = self.p_key.get().strip()
        val = self.p_val.get().strip()
        if not key:
            messagebox.showwarning("Missing parameter name",
                                   "Enter a parameter name first.", parent=self)
            return
        self._params.append([key, val])
        self._refresh_params()
        self.p_key.delete(0, "end")
        self.p_val.delete(0, "end")

    def remove_param(self):
        sel = self.tree.selection()
        if not sel:
            return
        del self._params[self.tree.index(sel[0])]
        self._refresh_params()

    def pick_color(self):
        current = "#808080"
        parts = self.color_var.get().split(":")
        if len(parts) == 3:
            try:
                current = "#%02x%02x%02x" % tuple(
                    max(0, min(255, int(p))) for p in parts)
            except ValueError:
                pass
        rgb, _hex = colorchooser.askcolor(color=current, parent=self,
                                          title="Choose building colour")
        if rgb:
            self.color_var.set("%d:%d:%d" % (int(rgb[0]), int(rgb[1]), int(rgb[2])))

    # -- OK --------------------------------------------------------------
    def ok(self):
        key = self.key_var.get().strip()
        cls = self.class_var.get().strip()
        display = self.display_var.get().strip() or key
        color = self.color_var.get().strip()
        hotkey = self.hotkey_var.get().strip()
        cost_res = self.cost_res_var.get().strip()
        cost_cnt = _to_int(self.cost_cnt_var.get())

        if not key:
            messagebox.showerror("Invalid building",
                                 "The building key cannot be empty.", parent=self)
            return
        if not IDENT_RE.match(key):
            messagebox.showerror("Invalid building",
                                 "The key must start with a letter/underscore "
                                 "and contain only letters, digits and '_'.",
                                 parent=self)
            return
        if cls not in BUILDING_CLASSES:
            messagebox.showerror("Invalid building",
                                 f"Unknown class '{cls}'.", parent=self)
            return

        cparts = color.split(":")
        if len(cparts) != 3 or any(_to_int(p) is None for p in cparts):
            messagebox.showerror("Invalid building",
                                 "Colour must be given as r:g:b (three integers).",
                                 parent=self)
            return

        if not cost_res:
            messagebox.showerror("Invalid building",
                                 "Please specify the cost resource.", parent=self)
            return
        if cost_cnt is None or cost_cnt < 1:
            messagebox.showerror("Invalid building",
                                 "The cost amount must be a positive integer.",
                                 parent=self)
            return

        self.result = {
            "key": key,
            "class": cls,
            "display": display,
            "color": color,
            "hotkey": hotkey,
            "cost": [cost_res, cost_cnt],
            "params": [list(p) for p in self._params],
        }
        self.destroy()


# ===========================================================================
# Tab: Resources
# ===========================================================================
class ResourcesTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app

        self.tree = ttk.Treeview(self, columns=("name",), show="headings",
                                 selectmode="browse")
        self.tree.heading("name", text="Resource name")
        self.tree.column("name", width=320, anchor="w")
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        bar = ttk.Frame(self)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(bar, text="Add", command=self.add).pack(side="left")
        ttk.Button(bar, text="Edit", command=self.edit).pack(side="left", padx=4)
        ttk.Button(bar, text="Remove", command=self.remove).pack(side="left")
        ttk.Button(bar, text="Move Up",
                   command=lambda: self.move(-1)).pack(side="left", padx=(18, 4))
        ttk.Button(bar, text="Move Down",
                   command=lambda: self.move(1)).pack(side="left")

        self.tree.bind("<Double-1>", lambda _e: self.edit())

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for name in self.app.resources:
            self.tree.insert("", "end", values=(name,))

    def _selected_index(self):
        sel = self.tree.selection()
        return self.tree.index(sel[0]) if sel else None

    def add(self):
        name = simpledialog.askstring("New resource", "Resource name:",
                                      parent=self)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        if name in self.app.resources:
            messagebox.showwarning("Duplicate",
                                   f"Resource '{name}' already exists.",
                                   parent=self)
            return
        self.app.resources.append(name)
        self.refresh()
        self.app.touch()
        self.app.set_status(f"Added resource '{name}'")

    def edit(self):
        idx = self._selected_index()
        if idx is None:
            messagebox.showinfo("Edit resource", "Select a resource first.",
                                parent=self)
            return
        old = self.app.resources[idx]
        new = simpledialog.askstring("Edit resource", "Resource name:",
                                     initialvalue=old, parent=self)
        if not new:
            return
        new = new.strip()
        if not new or new == old:
            return
        if new in self.app.resources:
            messagebox.showwarning("Duplicate",
                                   f"Resource '{new}' already exists.",
                                   parent=self)
            return
        self.app.resources[idx] = new
        self.refresh()
        self.app.touch()
        self.app.set_status(f"Renamed '{old}' to '{new}'")

    def remove(self):
        idx = self._selected_index()
        if idx is None:
            messagebox.showinfo("Remove resource", "Select a resource first.",
                                parent=self)
            return
        name = self.app.resources[idx]
        if messagebox.askyesno("Remove resource",
                               f"Remove resource '{name}'?", parent=self):
            del self.app.resources[idx]
            self.refresh()
            self.app.touch()
            self.app.set_status(f"Removed resource '{name}'")

    def move(self, delta):
        idx = self._selected_index()
        if idx is None:
            return
        new = idx + delta
        if 0 <= new < len(self.app.resources):
            items = self.app.resources
            items[idx], items[new] = items[new], items[idx]
            self.refresh()
            children = self.tree.get_children()
            self.tree.selection_set(children[new])
            self.tree.focus(children[new])
            self.app.touch()


# ===========================================================================
# Tab: Recipes
# ===========================================================================
class RecipesTab(ttk.Frame):
    COLUMNS = (("name", "Name", 170),
               ("output", "Output", 140),
               ("inputs", "Inputs", 300),
               ("time", "Time", 80))

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app

        self.tree = ttk.Treeview(self, columns=[c[0] for c in self.COLUMNS],
                                 show="headings", selectmode="browse")
        for key, title, width in self.COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width,
                             anchor="center" if key == "time" else "w")
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        bar = ttk.Frame(self)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(bar, text="Add", command=self.add).pack(side="left")
        ttk.Button(bar, text="Edit", command=self.edit).pack(side="left", padx=4)
        ttk.Button(bar, text="Remove", command=self.remove).pack(side="left")

        self.tree.bind("<Double-1>", lambda _e: self.edit())

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for rec in self.app.recipes:
            inputs = ", ".join(f"{res}:{cnt}" for res, cnt in rec["inputs"])
            self.tree.insert("", "end",
                             values=(rec["name"], rec["output"], inputs, rec["time"]))

    def _selected_index(self):
        sel = self.tree.selection()
        return self.tree.index(sel[0]) if sel else None

    def add(self):
        dlg = RecipeDialog(self, self.app)
        self.wait_window(dlg)
        if dlg.result:
            self.app.recipes.append(dlg.result)
            self.refresh()
            self.app.touch()
            self.app.set_status(f"Added recipe '{dlg.result['name']}'")

    def edit(self):
        idx = self._selected_index()
        if idx is None:
            messagebox.showinfo("Edit recipe", "Select a recipe first.",
                                parent=self)
            return
        dlg = RecipeDialog(self, self.app, self.app.recipes[idx])
        self.wait_window(dlg)
        if dlg.result:
            self.app.recipes[idx] = dlg.result
            self.refresh()
            self.app.touch()
            self.app.set_status(f"Updated recipe '{dlg.result['name']}'")

    def remove(self):
        idx = self._selected_index()
        if idx is None:
            messagebox.showinfo("Remove recipe", "Select a recipe first.",
                                parent=self)
            return
        name = self.app.recipes[idx]["name"]
        if messagebox.askyesno("Remove recipe",
                               f"Remove recipe '{name}'?", parent=self):
            del self.app.recipes[idx]
            self.refresh()
            self.app.touch()
            self.app.set_status(f"Removed recipe '{name}'")


# ===========================================================================
# Tab: Buildings
# ===========================================================================
class BuildingsTab(ttk.Frame):
    COLUMNS = (("key", "Key", 150),
               ("class", "Class", 100),
               ("display", "Display name", 150),
               ("color", "Color", 90),
               ("hotkey", "Hotkey", 60),
               ("cost", "Cost", 150),
               ("params", "Extra parameters", 220))

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app

        self.tree = ttk.Treeview(self, columns=[c[0] for c in self.COLUMNS],
                                 show="headings", selectmode="browse")
        for key, title, width in self.COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width,
                             anchor="center" if key in ("hotkey", "color") else "w")
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        bar = ttk.Frame(self)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(bar, text="Add", command=self.add).pack(side="left")
        ttk.Button(bar, text="Edit", command=self.edit).pack(side="left", padx=4)
        ttk.Button(bar, text="Remove", command=self.remove).pack(side="left")

        self.tree.bind("<Double-1>", lambda _e: self.edit())

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for bld in self.app.buildings:
            cost = (f"{bld['cost'][0]}:{bld['cost'][1]}"
                    if bld["cost"][0] else "")
            params = ", ".join(f"{k}={v}" for k, v in bld["params"])
            self.tree.insert("", "end",
                             values=(bld["key"], bld["class"], bld["display"],
                                     bld["color"], bld["hotkey"], cost, params))

    def _selected_index(self):
        sel = self.tree.selection()
        return self.tree.index(sel[0]) if sel else None

    def add(self):
        dlg = BuildingDialog(self, self.app)
        self.wait_window(dlg)
        if dlg.result:
            self.app.buildings.append(dlg.result)
            self.refresh()
            self.app.touch()
            self.app.set_status(f"Added building '{dlg.result['key']}'")

    def edit(self):
        idx = self._selected_index()
        if idx is None:
            messagebox.showinfo("Edit building", "Select a building first.",
                                parent=self)
            return
        dlg = BuildingDialog(self, self.app, self.app.buildings[idx])
        self.wait_window(dlg)
        if dlg.result:
            self.app.buildings[idx] = dlg.result
            self.refresh()
            self.app.touch()
            self.app.set_status(f"Updated building '{dlg.result['key']}'")

    def remove(self):
        idx = self._selected_index()
        if idx is None:
            messagebox.showinfo("Remove building", "Select a building first.",
                                parent=self)
            return
        key = self.app.buildings[idx]["key"]
        if messagebox.askyesno("Remove building",
                               f"Remove building '{key}'?", parent=self):
            del self.app.buildings[idx]
            self.refresh()
            self.app.touch()
            self.app.set_status(f"Removed building '{key}'")


# ===========================================================================
# Main application window
# ===========================================================================
class FactoryConfigApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Factory Builder – Config Editor")
        self.geometry("1100x700")
        self.minsize(820, 520)

        self.resources = []
        self.recipes = []
        self.buildings = []
        self.path = None
        self._dirty = False

        self._build_menu()
        self._build_ui()
        self._load_startup()

    # -- UI construction -------------------------------------------------
    def _build_menu(self):
        menubar = tk.Menu(self)

        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="Open…", accelerator="Ctrl+O",
                             command=self.open_file)
        filemenu.add_command(label="Save", accelerator="Ctrl+S",
                             command=self.save_file)
        filemenu.add_command(label="Save As…", accelerator="Ctrl+Shift+S",
                             command=self.save_file_as)
        filemenu.add_separator()
        filemenu.add_command(label="Reload from disk", command=self.reload_file)
        filemenu.add_separator()
        filemenu.add_command(label="Exit", command=self.on_close)
        menubar.add_cascade(label="File", menu=filemenu)

        toolsmenu = tk.Menu(menubar, tearoff=0)
        toolsmenu.add_command(label="Validate configuration",
                              command=self.validate_config)
        menubar.add_cascade(label="Tools", menu=toolsmenu)

        helpmenu = tk.Menu(menubar, tearoff=0)
        helpmenu.add_command(label="About", command=self.show_about)
        menubar.add_cascade(label="Help", menu=helpmenu)

        self.config(menu=menubar)

        self.bind("<Control-o>", lambda _e: self.open_file())
        self.bind("<Control-s>", lambda _e: self.save_file())
        self.bind("<Control-S>", lambda _e: self.save_file_as())

    def _build_ui(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(8, 0))

        self.resources_tab = ResourcesTab(self.notebook, self)
        self.recipes_tab = RecipesTab(self.notebook, self)
        self.buildings_tab = BuildingsTab(self.notebook, self)

        self.notebook.add(self.resources_tab, text="Resources")
        self.notebook.add(self.recipes_tab, text="Recipes")
        self.notebook.add(self.buildings_tab, text="Buildings")

        self.status_var = tk.StringVar(value="Ready.")
        status = ttk.Label(self, textvariable=self.status_var,
                           relief="sunken", anchor="w", padding=(6, 3))
        status.pack(fill="x", side="bottom")

        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # -- helpers ---------------------------------------------------------
    def set_status(self, text):
        self.status_var.set(text)

    def touch(self):
        self._dirty = True
        self._update_title()

    def _update_title(self):
        name = os.path.basename(self.path) if self.path else "(unsaved)"
        star = "*" if self._dirty else ""
        self.title(f"Factory Builder – Config Editor – {name}{star}")

    def _refresh_all(self):
        self.resources_tab.refresh()
        self.recipes_tab.refresh()
        self.buildings_tab.refresh()

    # -- file handling ---------------------------------------------------
    def _load_startup(self):
        if os.path.exists(CONFIG_FILE):
            self.load_file(CONFIG_FILE)
        else:
            self.set_status(f"No '{CONFIG_FILE}' found – use File ▸ Open "
                            f"to load a configuration.")
            self._update_title()

    def load_file(self, path):
        try:
            resources, recipes, buildings = parse_config(path)
        except OSError as exc:
            messagebox.showerror("Load failed",
                                 f"Could not read:\n{path}\n\n{exc}", parent=self)
            return
        self.resources = resources
        self.recipes = recipes
        self.buildings = buildings
        self.path = path
        self._dirty = False
        self._refresh_all()
        self._update_title()
        self.set_status(
            f"Loaded {path} – {len(resources)} resources, "
            f"{len(recipes)} recipes, {len(buildings)} buildings")

    def reload_file(self):
        if not self.path:
            return
        if self._dirty and not messagebox.askyesno(
                "Reload", "Discard unsaved changes and reload from disk?",
                parent=self):
            return
        self.load_file(self.path)

    def open_file(self):
        if self._dirty and not messagebox.askyesno(
                "Open", "Discard unsaved changes?", parent=self):
            return
        path = filedialog.askopenfilename(
            parent=self, title="Open configuration file",
            filetypes=[("Config files", "*.txt"), ("All files", "*.*")],
            initialfile=CONFIG_FILE)
        if path:
            self.load_file(path)

    def save_file(self):
        if not self.path:
            return self.save_file_as()
        self._write(self.path)

    def save_file_as(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="Save configuration file",
            defaultextension=".txt",
            filetypes=[("Config files", "*.txt"), ("All files", "*.*")],
            initialfile=os.path.basename(self.path) if self.path else CONFIG_FILE)
        if path:
            self._write(path)

    def _write(self, path):
        text = serialize_config(self.resources, self.recipes, self.buildings)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:
            messagebox.showerror("Save failed",
                                 f"Could not write:\n{path}\n\n{exc}", parent=self)
            return
        self.path = path
        self._dirty = False
        self._update_title()
        self.set_status(f"Saved to {path}")

    # -- tools -----------------------------------------------------------
    def validate_config(self):
        known = set(self.resources)
        problems = []

        seen = set()
        for name in self.resources:
            if name in seen:
                problems.append(f"Duplicate resource '{name}'.")
            seen.add(name)

        recipe_names = set()
        for rec in self.recipes:
            if rec["name"] in recipe_names:
                problems.append(f"Duplicate recipe '{rec['name']}'.")
            recipe_names.add(rec["name"])
            if not rec["output"]:
                problems.append(f"Recipe '{rec['name']}' has no output.")
            elif rec["output"] not in known:
                problems.append(f"Recipe '{rec['name']}': unknown output "
                                f"'{rec['output']}'.")
            for res, _cnt in rec["inputs"]:
                if res not in known:
                    problems.append(f"Recipe '{rec['name']}': unknown input "
                                    f"'{res}'.")

        building_keys = set()
        for bld in self.buildings:
            if bld["key"] in building_keys:
                problems.append(f"Duplicate building key '{bld['key']}'.")
            building_keys.add(bld["key"])
            if bld["class"] not in BUILDING_CLASSES:
                problems.append(f"Building '{bld['key']}': unknown class "
                                f"'{bld['class']}'.")
            if bld["cost"][0] and bld["cost"][0] not in known:
                problems.append(f"Building '{bld['key']}': unknown cost "
                                f"resource '{bld['cost'][0]}'.")

        if problems:
            messagebox.showwarning(
                "Validation",
                "Found {} issue(s):\n\n{}".format(
                    len(problems), "\n".join("• " + p for p in problems[:30])),
                parent=self)
            self.set_status(f"Validation: {len(problems)} issue(s) found.")
        else:
            messagebox.showinfo("Validation",
                                "No problems found – configuration looks good.",
                                parent=self)
            self.set_status("Validation: OK")

    def show_about(self):
        messagebox.showinfo(
            "About",
            "Factory Config Editor\n\n"
            "Edit [resources], [recipes] and [buildings] of a Factory\n"
            "Builder configuration file (factory_config.txt).\n\n"
            "Pure Python + Tkinter – no external dependencies.",
            parent=self)

    # -- close -----------------------------------------------------------
    def on_close(self):
        if self._dirty:
            answer = messagebox.askyesnocancel(
                "Unsaved changes",
                "You have unsaved changes. Save before closing?",
                parent=self)
            if answer is None:            # Cancel
                return
            if answer:                    # Yes
                self.save_file()
                if self._dirty:           # save failed / cancelled
                    return
        self.destroy()


# ===========================================================================
# Entry point
# ===========================================================================
if __name__ == "__main__":
    app = FactoryConfigApp()
    app.mainloop()