import React from 'react'
import {
  BookOpenCheck, ChevronsLeft, ChevronsRight, Clapperboard, FolderOpen, Home,
  Scissors, Send, Settings, X,
} from 'lucide-react'

export const SECTIONS = [
  { key: 'home', label: 'Home', icon: Home },
  { key: 'sources', label: 'Sources', icon: FolderOpen },
  { key: 'clips', label: 'Clips', icon: Scissors },
  { key: 'montage', label: 'Montage', icon: Clapperboard },
  { key: 'research', label: 'Research', icon: BookOpenCheck },
  { key: 'publish', label: 'Publish & Excel', icon: Send },
  { key: 'settings', label: 'Settings', icon: Settings },
]

export default function Sidebar({
  section, onNavigate, collapsed, onToggleCollapsed, mobileOpen, onCloseMobile,
}) {
  return (
    <>
      {mobileOpen && <button className="sidebar-backdrop" aria-label="Close navigation" onClick={onCloseMobile} />}
      <aside className={`sidebar ${collapsed ? 'collapsed' : ''} ${mobileOpen ? 'open' : ''}`} aria-label="Primary navigation">
        <div className="sidebar-brand">
          {collapsed ? (
            <div className="brand-mark brand-mark-compact" aria-label="EMC2">E<sup>2</sup></div>
          ) : (
            <div className="brand-mark">EMC<sup>2</sup></div>
          )}
          {!collapsed && <div className="brand-sub">Erster Mond<br />Clipping Console</div>}
          <button
            className="btn btn-sm btn-ghost sidebar-collapse desktop-only"
            onClick={onToggleCollapsed}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <ChevronsRight size={14} /> : <ChevronsLeft size={14} />}
          </button>
          <button className="btn btn-sm btn-ghost sidebar-collapse mobile-only" onClick={onCloseMobile} aria-label="Close navigation">
            <X size={14} />
          </button>
        </div>

        <nav className="sidebar-nav">
          {SECTIONS.map(({ key, label, icon: Icon }, index) => (
            <button
              key={key}
              className={`nav-item ${section === key ? 'active' : ''}`}
              onClick={() => onNavigate(key)}
              aria-current={section === key ? 'page' : undefined}
              title={collapsed ? label : undefined}
            >
              <span className="nav-index mono">{String(index + 1).padStart(2, '0')}</span>
              <Icon size={16} className="nav-icon" />
              {!collapsed && <span className="nav-label">{label}</span>}
            </button>
          ))}
        </nav>

        <div className="sidebar-foot">
          {!collapsed ? (
            <>
              <span className="tiny muted mono">LOCAL ONLY · v0.1.0-alpha</span>
              <span className="tiny muted mono">127.0.0.1 · no cloud video AI</span>
            </>
          ) : (
            <>
              <span className="tiny muted mono" title="Local only">L</span>
              <button
                className="btn btn-sm btn-ghost"
                onClick={onToggleCollapsed}
                aria-label="Expand sidebar"
                title="Expand sidebar"
              >
                <ChevronsRight size={14} />
              </button>
            </>
          )}
        </div>
      </aside>
    </>
  )
}
