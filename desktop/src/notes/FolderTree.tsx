// The notes folder tree. ↑/↓ move, ←/→ collapse/expand, Enter opens. Plain-letter keys
// (n, f, r, x, t, /, #, g, c, s) are handled by NotesView, which owns the actions.
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef } from "react";
import { rowCls } from "../components/ui";
import type { TreeNode } from "../types";

export interface TreeHandle {
  focus(): void;
}

interface Props {
  nodes: TreeNode[];
  expanded: Set<string>;
  selected: string | null;
  current: string | null; // the open note
  onSelect(path: string): void;
  onToggle(path: string): void;
  onOpen(node: TreeNode): void;
  onKeyDown(e: React.KeyboardEvent): void;
  label?: string; // the tree's accessible name (default "Notes")
  pickOnDoubleClick?: boolean; // pickers: a click only selects; double-click (or Enter) opens
  emptyText?: string;
}

interface Row {
  node: TreeNode;
  depth: number;
}

function flatten(nodes: TreeNode[], expanded: Set<string>, depth = 0, out: Row[] = []): Row[] {
  for (const node of nodes) {
    out.push({ node, depth });
    if (node.type === "folder" && expanded.has(node.path) && node.children) flatten(node.children, expanded, depth + 1, out);
  }
  return out;
}

export function findNode(nodes: TreeNode[], path: string): TreeNode | null {
  for (const n of nodes) {
    if (n.path === path) return n;
    if (n.children) {
      const found = findNode(n.children, path);
      if (found) return found;
    }
  }
  return null;
}

const FolderTree = forwardRef<TreeHandle, Props>(function FolderTree(
  { nodes, expanded, selected, current, onSelect, onToggle, onOpen, onKeyDown, label = "Notes", emptyText = "No notes yet. Press n for a new note.", pickOnDoubleClick = false },
  ref,
) {
  const list = useRef<HTMLUListElement>(null);
  const rows = useMemo(() => flatten(nodes, expanded), [nodes, expanded]);
  const index = rows.findIndex((r) => r.node.path === selected);

  useImperativeHandle(ref, () => ({ focus: () => list.current?.focus() }));

  useEffect(() => {
    list.current?.querySelector(`[data-path="${CSS.escape(selected ?? "")}"]`)?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  const handleKey = (e: React.KeyboardEvent) => {
    const row = rows[index];
    const move = (i: number) => rows[i] && onSelect(rows[i].node.path);
    switch (e.key) {
      case "ArrowDown":
        move(index < 0 ? 0 : Math.min(index + 1, rows.length - 1));
        break;
      case "ArrowUp":
        move(Math.max(index - 1, 0));
        break;
      case "Home":
        move(0);
        break;
      case "End":
        move(rows.length - 1);
        break;
      case "ArrowRight":
        if (row?.node.type === "folder" && !expanded.has(row.node.path)) onToggle(row.node.path);
        else move(index + 1);
        break;
      case "ArrowLeft":
        if (row?.node.type === "folder" && expanded.has(row.node.path)) onToggle(row.node.path);
        else {
          const parent = row?.node.path.includes("/") ? row.node.path.slice(0, row.node.path.lastIndexOf("/")) : null;
          if (parent) onSelect(parent);
        }
        break;
      case "Enter":
        if (row) onOpen(row.node);
        break;
      default:
        return onKeyDown(e);
    }
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <ul
      ref={list}
      role="tree"
      aria-label={label}
      tabIndex={0}
      data-autofocus
      onKeyDown={handleKey}
      aria-activedescendant={selected ? `tree-${selected}` : undefined}
      className="h-full overflow-y-auto px-1.5 py-1 outline-none"
    >
      {rows.map(({ node, depth }) => {
        const isFolder = node.type === "folder";
        const open = expanded.has(node.path);
        return (
          <li
            key={node.path}
            id={`tree-${node.path}`}
            data-path={node.path}
            role="treeitem"
            aria-selected={node.path === selected}
            aria-expanded={isFolder ? open : undefined}
            onClick={() => {
              onSelect(node.path);
              if (isFolder) onToggle(node.path);
              else if (!pickOnDoubleClick) onOpen(node);
            }}
            onDoubleClick={pickOnDoubleClick ? () => onOpen(node) : undefined}
            style={{ paddingLeft: `${depth * 0.9 + 0.4}rem` }}
            className={`flex cursor-default items-center gap-1.5 truncate rounded-md py-0.5 pr-2 text-[0.88rem] ${rowCls(node.path === selected)} ${node.path === current ? "font-semibold text-accent" : ""} ${node.type === "file" ? "text-muted" : ""}`}
          >
            <span className="w-3 shrink-0 text-center text-[0.7rem] text-muted">{isFolder ? (open ? "▾" : "▸") : ""}</span>
            <span className="truncate">{isFolder ? node.name : node.name.replace(/\.md$/, "")}</span>
          </li>
        );
      })}
      {rows.length === 0 && <li className="px-3 py-6 text-center text-[0.85rem] text-muted">{emptyText}</li>}
    </ul>
  );
});

export default FolderTree;
