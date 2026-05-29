#!/usr/bin/env python3
"""
Grant workspace read permissions recursively for notebooks/files/directories.

Usage:
  python scripts/grant_workspace_acl.py \
    --root-path "/Workspace/Users/me@example.com/ai-genie-space-generator-main" \
    --principal-type service_principal \
    --principal "app-xxxx genie-space-generator" \
    --permission-level CAN_READ
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

from databricks.sdk import WorkspaceClient


@dataclass
class Obj:
    path: str
    object_type: str


def _list_tree(w: WorkspaceClient, root_path: str) -> list[Obj]:
    out: list[Obj] = []
    stack = [root_path]
    seen = set()
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        resp = w.api_client.do("GET", "/api/2.0/workspace/list", query={"path": cur})
        objects = resp.get("objects", []) if isinstance(resp, dict) else []
        for o in objects:
            p = o.get("path")
            t = o.get("object_type")
            if not p or not t:
                continue
            out.append(Obj(path=p, object_type=t))
            if t == "DIRECTORY":
                stack.append(p)
    return out


def _resource_type(object_type: str) -> str | None:
    # Databricks permissions object types for workspace ACL API
    if object_type == "NOTEBOOK":
        return "notebooks"
    if object_type == "FILE":
        return "files"
    if object_type == "DIRECTORY":
        return "directories"
    return None


def _acl_entry(principal_type: str, principal: str, permission_level: str) -> dict:
    key = "service_principal_name" if principal_type == "service_principal" else "user_name"
    return {
        key: principal,
        "permission_level": permission_level,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--root-path", required=True)
    p.add_argument("--principal-type", choices=["service_principal", "user"], required=True)
    p.add_argument("--principal", required=True)
    p.add_argument("--permission-level", default="CAN_READ")
    args = p.parse_args()

    w = WorkspaceClient()
    acl = {"access_control_list": [_acl_entry(args.principal_type, args.principal, args.permission_level)]}

    objs = _list_tree(w, args.root_path)
    applied = 0
    skipped = 0
    failures: list[str] = []

    # Include root path directory itself first
    root_targets = [Obj(path=args.root_path, object_type="DIRECTORY")] + objs

    for obj in root_targets:
        rtype = _resource_type(obj.object_type)
        if not rtype:
            skipped += 1
            continue
        endpoint = f"/api/2.0/permissions/{rtype}/{obj.path}"
        try:
            w.api_client.do("PUT", endpoint, body=acl)
            applied += 1
        except Exception as e:
            failures.append(f"{obj.object_type}:{obj.path} -> {e}")

    print(f"ACL applied: {applied}, skipped: {skipped}, failures: {len(failures)}")
    if failures:
        print("First failures:")
        for item in failures[:20]:
            print(f"- {item}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

