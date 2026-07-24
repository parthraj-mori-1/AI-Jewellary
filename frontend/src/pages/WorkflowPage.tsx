import { useState, useCallback, useEffect } from "react";
import { useAuth } from "../hooks/useAuth";
import { useDesignSession } from "../hooks/useDesignSession";
import api from "../services/api";
import { DesignTab } from "./tabs/DesignTab";
import { MaterialTab } from "./tabs/MaterialTab";
import { AccessoryTab } from "./tabs/AccessoryTab";
import { ResourceCostTab } from "./tabs/ResourceCostTab";
import { TryOnTab } from "./tabs/TryOnTab";
import { SessionHistory } from "../components/session/SessionHistory";
import { BranchExplorer } from "../components/session/BranchExplorer";
import { toS3Url } from "../utils/s3url";
import type { DesignImage } from "../types";
import "./WorkflowPage.css";

type TabId = "design" | "material" | "accessory" | "resource-cost" | "tryon";

interface TabConfig {
  id: TabId;
  label: string;
}

const TABS: TabConfig[] = [
  { id: "design", label: "✨ Design Generation" },
  { id: "material", label: "💎 Material & Finish" },
  { id: "accessory", label: "✦ Accessory Matching" },
  { id: "resource-cost", label: "📋 Resource & Cost" },
  { id: "tryon", label: "👤 Virtual Try-On" },
];

export function WorkflowPage() {
  const { user, logout } = useAuth();
  const {
    session,
    loading: sessionLoading,
    error: sessionError,
    expiryInfo,
    selectItem,
    deleteItem,
    branchItem,
    refresh,
    isAtItemLimit,
    getBranchCount,
    isAtBranchLimit,
  } = useDesignSession();

  const [activeTab, setActiveTab] = useState<TabId>("design");
  const [selectedDesign, setSelectedDesign] = useState<DesignImage | null>(null);
  const [showBranches, setShowBranches] = useState(false);

  // Auto-select the first selected/approved design from session on load
  useEffect(() => {
    if (session && !selectedDesign) {
      const selectedItem = session.items.find((item) => item.is_selected);
      if (selectedItem) {
        setSelectedDesign({
          image_id: selectedItem.item_id,
          url: toS3Url(selectedItem.image_url),
          thumbnail_url: toS3Url(selectedItem.image_url),
          created_at: selectedItem.created_at,
        });
      }
    }
  }, [session, selectedDesign]);

  const handleDesignSelect = useCallback((design: DesignImage) => {
    setSelectedDesign(design);
  }, []);

  const handleSessionItemSelect = useCallback(
    async (itemId: string) => {
      if (!session) return;
      const item = session.items.find((i) => i.item_id === itemId);
      
      if (item?.is_selected) {
        // Unselect (deactivate)
        try {
          await api.post(`/session/unselect/${itemId}`);
          setSelectedDesign(null);
          await refresh();
        } catch {
          // ignore
        }
      } else {
        // Select (activate)
        await selectItem(itemId);
        if (item) {
          setSelectedDesign({
            image_id: item.item_id,
            url: toS3Url(item.image_url),
            thumbnail_url: toS3Url(item.image_url),
            created_at: item.created_at,
          });
        }
      }
    },
    [selectItem, session, refresh]
  );

  const handleLogout = useCallback(async () => {
    await logout();
  }, [logout]);

  const handleDeleteItem = useCallback(async (itemId: string) => {
    await deleteItem(itemId);
  }, [deleteItem]);

  const handleTabChange = useCallback((tabId: TabId) => {
    setActiveTab(tabId);
  }, []);

  return (
    <div className="workflow-page">
      {/* Header */}
      <header className="workflow-header">
        <h1 className="workflow-header__title">AI Jewelry Design Assistant</h1>
        <div className="workflow-header__actions">
          <span className="workflow-header__user">{user?.username}</span>
          <button
            type="button"
            className="workflow-header__logout"
            onClick={handleLogout}
          >
            Sign Out
          </button>
        </div>
      </header>

      <div className="workflow-layout">
        {/* Left sidebar navigation */}
        <nav className="workflow-tabs" aria-label="Workflow steps">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`workflow-tabs__tab ${activeTab === tab.id ? "workflow-tabs__tab--active" : ""}`}
              onClick={() => handleTabChange(tab.id)}
              aria-selected={activeTab === tab.id}
              role="tab"
            >
              {tab.label}
            </button>
          ))}
        </nav>

        {/* Main content area */}
        <main className="workflow-main">
          {/* Tab content */}
          <div className="workflow-content" role="tabpanel">
            {activeTab === "design" && (
              <DesignTab
                onDesignSelect={handleDesignSelect}
                selectedDesign={selectedDesign}
                onRefreshSession={refresh}
              />
            )}
            {activeTab === "material" && (
              <MaterialTab
                selectedDesign={selectedDesign}
                onRefreshSession={refresh}
              />
            )}
            {activeTab === "accessory" && (
              <AccessoryTab
                selectedDesign={selectedDesign}
                sessionDesigns={
                  session?.items
                    .filter((item) => item.item_type === "design" || item.item_type === "material_change")
                    .map((item) => ({
                      image_id: item.image_url,
                      url: toS3Url(item.image_url),
                      thumbnail_url: toS3Url(item.image_url),
                    })) ?? []
                }
                onDesignSelect={async (design) => {
                  handleDesignSelect(design);
                  try {
                    await api.post(`/session/select/${design.image_id}`);
                    await refresh();
                  } catch { /* ignore */ }
                }}
              />
            )}
            {activeTab === "resource-cost" && (
              <ResourceCostTab />
            )}
            {activeTab === "tryon" && (
              <TryOnTab selectedDesign={selectedDesign} />
            )}
          </div>
        </main>

        {/* Session sidebar */}
        <aside className="workflow-sidebar">
          <div className="workflow-sidebar__header">
            <h2>Session History</h2>
            <button
              type="button"
              className="workflow-sidebar__toggle"
              onClick={() => setShowBranches(!showBranches)}
            >
              {showBranches ? "Timeline" : "Branches"}
            </button>
          </div>

          {sessionLoading && <p className="workflow-sidebar__loading">Loading session...</p>}
          {sessionError && (
            <p className="workflow-sidebar__error" role="alert">
              {sessionError}
            </p>
          )}

          {!sessionLoading && session && !showBranches && (
            <SessionHistory
              items={session.items}
              expiryInfo={expiryInfo}
              isAtItemLimit={isAtItemLimit}
              onSelectItem={handleSessionItemSelect}
              onDeleteItem={handleDeleteItem}
              onRefresh={refresh}
            />
          )}

          {!sessionLoading && session && showBranches && (
            <BranchExplorer
              items={session.items}
              branches={session.branches}
              onBranchItem={branchItem}
              getBranchCount={getBranchCount}
              isAtBranchLimit={isAtBranchLimit}
            />
          )}
        </aside>
      </div>
    </div>
  );
}
