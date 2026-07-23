import { useMemo } from "react";
import type { SessionItem } from "../../types";
import { toS3Url } from "../../utils/s3url";

/** Max branches allowed per parent item */
const MAX_BRANCHES_PER_PARENT = 10;

export interface BranchExplorerProps {
  items: SessionItem[];
  branches: Record<string, string[]>;
  onBranchItem: (itemId: string) => void;
  getBranchCount: (parentId: string) => number;
  isAtBranchLimit: (parentId: string) => boolean;
}

interface TreeNode {
  item: SessionItem;
  children: TreeNode[];
}

/**
 * Builds a tree structure from flat items and branch mapping.
 */
function buildTree(items: SessionItem[], branches: Record<string, string[]>): TreeNode[] {
  const itemMap = new Map<string, SessionItem>();
  for (const item of items) {
    itemMap.set(item.item_id, item);
  }

  // Find root items (those without a parent_id)
  const roots: TreeNode[] = [];
  const nodeMap = new Map<string, TreeNode>();

  // Create nodes for all items
  for (const item of items) {
    nodeMap.set(item.item_id, { item, children: [] });
  }

  // Build parent-child relationships using both parent_id and branches map
  for (const item of items) {
    const node = nodeMap.get(item.item_id)!;
    if (item.parent_id && nodeMap.has(item.parent_id)) {
      nodeMap.get(item.parent_id)!.children.push(node);
    } else {
      roots.push(node);
    }
  }

  // Also populate from branches map for any missed relationships
  for (const [parentId, childIds] of Object.entries(branches)) {
    const parentNode = nodeMap.get(parentId);
    if (!parentNode) continue;
    for (const childId of childIds) {
      const childNode = nodeMap.get(childId);
      if (childNode && !parentNode.children.includes(childNode)) {
        parentNode.children.push(childNode);
      }
    }
  }

  return roots;
}

/**
 * Maps item_type to a short label for the branch view
 */
function getShortLabel(itemType: string): string {
  switch (itemType) {
    case "design":
      return "D";
    case "material_change":
      return "M";
    case "accessory_match":
      return "A";
    case "resource_id":
      return "R";
    case "tryon":
      return "T";
    default:
      return "?";
  }
}

interface BranchNodeProps {
  node: TreeNode;
  depth: number;
  getBranchCount: (parentId: string) => number;
  isAtBranchLimit: (parentId: string) => boolean;
  onBranchItem: (itemId: string) => void;
}

function BranchNode({
  node,
  depth,
  getBranchCount,
  isAtBranchLimit,
  onBranchItem,
}: BranchNodeProps) {
  const branchCount = getBranchCount(node.item.item_id);
  const atLimit = isAtBranchLimit(node.item.item_id);

  return (
    <li
      className="branch-explorer__node"
      role="treeitem"
      aria-expanded={node.children.length > 0 ? "true" : undefined}
      aria-label={`${node.item.item_type} item, ${branchCount} of ${MAX_BRANCHES_PER_PARENT} branches used`}
    >
      <div
        className={`branch-explorer__item ${node.item.is_selected ? "branch-explorer__item--selected" : ""}`}
        style={{ marginLeft: `${depth * 24}px` }}
      >
        {/* Visual connector for child nodes */}
        {depth > 0 && (
          <span className="branch-explorer__connector" aria-hidden="true">
            └─
          </span>
        )}

        {/* Node icon/badge */}
        <span
          className="branch-explorer__type-badge"
          title={node.item.item_type}
          aria-hidden="true"
        >
          {getShortLabel(node.item.item_type)}
        </span>

        {/* Thumbnail */}
        <img
          src={toS3Url(node.item.image_url)}
          alt={`${node.item.item_type} branch item`}
          className="branch-explorer__thumbnail"
          loading="lazy"
        />

        {/* Branch info and action */}
        <div className="branch-explorer__info">
          <span className="branch-explorer__branch-count">
            {branchCount}/{MAX_BRANCHES_PER_PARENT} branches
          </span>

          {atLimit ? (
            <span
              className="branch-explorer__limit-badge"
              role="status"
              aria-label="Branch limit reached"
            >
              Limit reached
            </span>
          ) : (
            <button
              type="button"
              className="branch-explorer__branch-btn"
              onClick={() => onBranchItem(node.item.item_id)}
              aria-label={`Create branch from this ${node.item.item_type} item`}
            >
              + Branch
            </button>
          )}
        </div>
      </div>

      {/* Render children recursively */}
      {node.children.length > 0 && (
        <ul className="branch-explorer__children" role="group">
          {node.children.map((child) => (
            <BranchNode
              key={child.item.item_id}
              node={child}
              depth={depth + 1}
              getBranchCount={getBranchCount}
              isAtBranchLimit={isAtBranchLimit}
              onBranchItem={onBranchItem}
            />
          ))}
        </ul>
      )}
    </li>
  );
}

/**
 * BranchExplorer displays the branching structure of session items as a visual tree.
 * Shows branch counts and limits per parent, and allows creating new branches.
 *
 * Requirements: 7.5, 7.6
 */
export function BranchExplorer({
  items,
  branches,
  onBranchItem,
  getBranchCount,
  isAtBranchLimit,
}: BranchExplorerProps) {
  const tree = useMemo(() => buildTree(items, branches), [items, branches]);

  if (items.length === 0) {
    return (
      <div className="branch-explorer" role="region" aria-label="Branch Explorer">
        <h3 className="branch-explorer__title">Design Branches</h3>
        <p className="branch-explorer__empty">
          No design branches yet. Generate a design to start exploring branches.
        </p>
      </div>
    );
  }

  return (
    <div className="branch-explorer" role="region" aria-label="Branch Explorer">
      <h3 className="branch-explorer__title">Design Branches</h3>
      <p className="branch-explorer__description">
        Create up to {MAX_BRANCHES_PER_PARENT} branches from any design to explore different
        directions without losing your original work.
      </p>

      <ul className="branch-explorer__tree" role="tree" aria-label="Design branch tree">
        {tree.map((rootNode) => (
          <BranchNode
            key={rootNode.item.item_id}
            node={rootNode}
            depth={0}
            getBranchCount={getBranchCount}
            isAtBranchLimit={isAtBranchLimit}
            onBranchItem={onBranchItem}
          />
        ))}
      </ul>
    </div>
  );
}

export default BranchExplorer;
