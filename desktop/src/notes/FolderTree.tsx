// The notes folder tree. ↑/↓ move, ←/→ collapse/expand, Enter opens. Plain-letter keys
// (n, f, r, x, t, /, #, g, c, s) are handled by NotesView, which owns the actions.
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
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
  onDeselect?(): void; // click the empty space below the items (or Esc): nothing selected
  onMove?(path: string, folder: string): void; // drag and drop; folder "" = the vault's top level
}

const DRAG_TYPE = "application/x-selforg-path";

const parentOf = (path: string) => (path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "");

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
  { nodes, expanded, selected, current, onSelect, onToggle, onOpen, onKeyDown, label = "Notes", emptyText = "No notes yet. Press n for a new note.", pickOnDoubleClick = false, onDeselect, onMove },
  ref,
) {
  const list = useRef<HTMLUListElement>(null);
  const rows = useMemo(() => flatten(nodes, expanded), [nodes, expanded]);
  const index = rows.findIndex((r) => r.node.path === selected);

  useImperativeHandle(ref, () => ({ focus: () => list.current?.focus() }));

  // ---- drag and drop: drop on a folder to move into it, on a note to move next to it,
  // or on the empty space to move to the top level.
  const [dragging, setDragging] = useState<string | null>(null);
  const [dropTo, setDropTo] = useState<string | null>(null); // folder under the pointer ("" = top level)
  const hoverTimer = useRef<{ folder: string; timer: number } | null>(null);

  const canDrop = (src: string, folder: string) =>
    folder !== parentOf(src) && folder !== src && !folder.startsWith(src + "/");
  const clearHover = () => {
    if (hoverTimer.current) clearTimeout(hoverTimer.current.timer);
    hoverTimer.current = null;
  };
  const endDrag = () => {
    setDragging(null);
    setDropTo(null);
    clearHover();
  };
  const over = (e: React.DragEvent, folder: string) => {
    if (!dragging || !e.dataTransfer.types.includes(DRAG_TYPE)) return;
    e.stopPropagation();
    if (!canDrop(dragging, folder)) {
      setDropTo(null);
      return;
    }
    e.preventDefault(); // allow the drop
    e.dataTransfer.dropEffect = "move";
    setDropTo(folder);
    // Hovering over a closed folder opens it after a moment, to drop deeper inside.
    if (folder && hoverTimer.current?.folder !== folder) {
      clearHover();
      hoverTimer.current = {
        folder,
        timer: window.setTimeout(() => !expanded.has(folder) && findNode(nodes, folder)?.type === "folder" && onToggle(folder), 700),
      };
    }
  };
  const drop = (e: React.DragEvent, folder: string) => {
    const src = e.dataTransfer.getData(DRAG_TYPE);
    e.preventDefault();
    e.stopPropagation();
    endDrag();
    if (src && onMove && canDrop(src, folder)) onMove(src, folder);
  };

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
      case "Escape":
        if (!selected || !onDeselect) return onKeyDown(e);
        onDeselect();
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
      onClick={(e) => e.target === e.currentTarget && onDeselect?.()}
      onDragOver={onMove ? (e) => over(e, "") : undefined}
      onDragLeave={onMove ? (e) => e.target === e.currentTarget && setDropTo(null) : undefined}
      onDrop={onMove ? (e) => drop(e, "") : undefined}
      className={`h-full overflow-y-auto rounded-md px-1.5 pt-1 pb-8 outline-none ${dropTo === "" ? "bg-accent/10 ring-1 ring-accent/60 ring-inset" : ""}`}
    >
      {rows.map(({ node, depth }) => {
        const isFolder = node.type === "folder";
        const open = expanded.has(node.path);
        const folder = isFolder ? node.path : parentOf(node.path); // where a drop here goes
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
            draggable={!!onMove}
            onDragStart={onMove ? (e) => {
              e.dataTransfer.setData(DRAG_TYPE, node.path);
              e.dataTransfer.setData("text/plain", node.path);
              e.dataTransfer.effectAllowed = "move";
              setDragging(node.path);
            } : undefined}
            onDragEnd={onMove ? endDrag : undefined}
            onDragOver={onMove ? (e) => over(e, folder) : undefined}
            onDrop={onMove ? (e) => drop(e, folder) : undefined}
            style={{ paddingLeft: `${depth * 0.9 + 0.4}rem` }}
            className={`flex cursor-default items-center gap-1.5 truncate rounded-md py-0.5 pr-2 text-[0.88rem] ${rowCls(node.path === selected)} ${node.path === current ? "font-semibold text-accent" : ""} ${node.type === "file" ? "text-muted" : ""} ${dragging === node.path ? "opacity-50" : ""} ${isFolder && dropTo === node.path ? "ring-1 ring-accent ring-inset bg-accent/15" : ""}`}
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
