#!/usr/bin/env sh
swaymsg -t get_tree | python3 -c '
import json, sys
def walk(n):
    if isinstance(n, dict):
        if n.get("type") in ("con", "floating_con"):
            wp = n.get("window_properties") or {}
            app, cls, title = n.get("app_id"), wp.get("class"), n.get("name")
            if app or cls:
                print("app_id=%r class=%r title=%r floating=%r" % (app, cls, title, n.get("floating")))
        for c in n.get("nodes", []) + n.get("floating_nodes", []):
            walk(c)
walk(json.load(sys.stdin))
'
